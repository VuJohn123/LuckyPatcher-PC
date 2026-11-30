"""Test unpacker orchestrator + config wiring — no hardware."""
from __future__ import annotations

import struct
import zipfile

from unpacker import UnpackConfig, unpack_apk
from unpacker.base import DexDump, UnpackerBackend


def make_dex(marker: bytes = b"ABCD") -> bytes:
    header = bytearray(0x70)
    header[0:8] = b"dex\n035\x00"
    body = marker
    struct.pack_into("<I", header, 0x20, 0x70 + len(body))
    struct.pack_into("<I", header, 0x24, 0x70)
    struct.pack_into("<I", header, 0x28, 0x12345678)
    return bytes(header) + body


def make_fake_apk(path: str) -> None:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("AndroidManifest.xml", b"<manifest/>")
        z.writestr("classes.dex", b"OLD")
        z.writestr("META-INF/CERT.RSA", b"sig")


class StubBackend(UnpackerBackend):
    name = "stub"

    def __init__(self, dumps):
        self._dumps = dumps

    def available(self):
        return True, "stub"

    def dump(self, package, *, log_callback=print):
        return self._dumps


class TestOrchestrator:
    def test_success(self, tmp_path):
        src = str(tmp_path / "in.apk")
        make_fake_apk(src)
        backend = StubBackend([DexDump(data=make_dex(b"NEW"))])
        res = unpack_apk(src, package="com.example", backend=backend,
                         log_callback=lambda *_: None)
        assert res.success
        assert res.dex_count == 1
        assert res.repacked_apk.endswith(".unpacked.apk")
        with zipfile.ZipFile(res.repacked_apk) as z:
            assert z.read("classes.dex").startswith(b"dex\n")

    def test_disabled(self, tmp_path):
        src = str(tmp_path / "in.apk")
        make_fake_apk(src)
        cfg = UnpackConfig(enabled=False)
        res = unpack_apk(src, backend=StubBackend([]), config=cfg,
                         log_callback=lambda *_: None)
        assert not res.success
        assert "disabled" in res.error

    def test_missing_apk(self, tmp_path):
        res = unpack_apk(str(tmp_path / "nope.apk"),
                         backend=StubBackend([]),
                         log_callback=lambda *_: None)
        assert not res.success
        assert "not found" in res.error

    def test_no_dex(self, tmp_path):
        src = str(tmp_path / "in.apk")
        make_fake_apk(src)
        res = unpack_apk(src, backend=StubBackend([]),
                         log_callback=lambda *_: None)
        assert not res.success
        assert "no valid dex" in res.error

    def test_dump_raises(self, tmp_path):
        src = str(tmp_path / "in.apk")
        make_fake_apk(src)

        class BoomBackend(StubBackend):
            def dump(self, package, *, log_callback=print):
                raise RuntimeError("boom")

        res = unpack_apk(src, backend=BoomBackend([]),
                         log_callback=lambda *_: None)
        assert not res.success
        assert "dump failed" in res.error

    def test_custom_output(self, tmp_path):
        src = str(tmp_path / "in.apk")
        out = str(tmp_path / "custom.apk")
        make_fake_apk(src)
        res = unpack_apk(src, output_apk=out,
                         backend=StubBackend([DexDump(data=make_dex())]),
                         log_callback=lambda *_: None)
        assert res.success
        assert res.repacked_apk == out


class TestUnpackConfig:
    def test_defaults(self):
        c = UnpackConfig()
        assert c.enabled and c.backend == "auto" and c.launch == "spawn"

    def test_from_dict(self):
        c = UnpackConfig.from_config_dict({
            "enabled": False, "backend": "frida", "device": "ABC123",
            "launch": "attach", "package": "com.x", "max_dump_mb": 128,
        })
        assert not c.enabled
        assert c.backend == "frida"
        assert c.device == "ABC123"
        assert c.launch == "attach"
        assert c.package == "com.x"
        assert c.max_dump_mb == 128

    def test_from_none(self):
        c = UnpackConfig.from_config_dict(None)
        assert c.enabled


class TestConfigSection:
    def test_default_config_has_unpacker(self):
        from core.config import _DEFAULTS
        assert "unpacker" in _DEFAULTS
        u = _DEFAULTS["unpacker"]
        assert u["enabled"] is True
        assert u["backend"] == "auto"

    def test_yaml_has_unpacker(self):
        from core.config import _project_root
        path = _project_root() / "config" / "default.yaml"
        text = path.read_text(encoding="utf-8")
        assert "unpacker:" in text
