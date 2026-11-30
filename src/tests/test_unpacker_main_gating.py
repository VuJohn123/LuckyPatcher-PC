"""Test main._try_unpack gating — honest degrade, no hardware."""
from __future__ import annotations

import struct
import zipfile

import main as main_mod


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


class TestTryUnpackGating:
    def test_disabled_returns_original(self, tmp_path):
        src = str(tmp_path / "in.apk")
        make_fake_apk(src)
        logs = []
        out = main_mod._try_unpack(
            src, "com.x", {"unpacker": {"enabled": True}},
            unpack_enabled=False, unpack_device=None,
            log_callback=logs.append,
        )
        assert out == src

    def test_config_disabled_returns_original(self, tmp_path):
        src = str(tmp_path / "in.apk")
        make_fake_apk(src)
        out = main_mod._try_unpack(
            src, "com.x", {"unpacker": {"enabled": False}},
            unpack_enabled=None, unpack_device=None,
            log_callback=lambda *_: None,
        )
        assert out == src

    def test_no_device_degrades_honestly(self, tmp_path):
        src = str(tmp_path / "in.apk")
        make_fake_apk(src)
        logs = []
        # No device / frida reachable in CI → returns original, no raise.
        out = main_mod._try_unpack(
            src, "com.x",
            {"unpacker": {"enabled": True, "backend": "frida",
                          "device": "nonexistent-serial"}},
            unpack_enabled=True, unpack_device="nonexistent-serial",
            log_callback=logs.append,
        )
        assert out == src
        assert any("Unpack" in m for m in logs)
