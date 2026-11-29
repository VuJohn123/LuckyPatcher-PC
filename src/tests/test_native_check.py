"""Test scanner/checks/native_check.py — native .so triage."""
from __future__ import annotations

import struct
import zipfile

from scanner.checks.native_check import check_native


def _make_elf(arch_machine: int, strings: list[bytes]) -> bytes:
    """Build a minimal but valid ELF header + trailing string blob."""
    header = bytearray(b"\x7fELF")
    header.append(2)   # ELFCLASS64
    header.append(1)   # ELFDATA2LSB
    header.append(1)   # EV_CURRENT
    header += b"\x00" * 9  # padding to 16 bytes (e_ident)
    header += struct.pack("<H", 0)  # e_type @ offset 16
    header += struct.pack("<H", arch_machine)  # e_machine @ offset 18
    body = b"\x00".join(strings)
    return bytes(header) + body


def _make_apk(path, libs: dict[str, bytes]):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in libs.items():
            z.writestr(name, data)
        z.writestr("classes.dex", b"dex\n035\x00")


def test_no_libs_returns_none(tmp_path):
    apk = tmp_path / "a.apk"
    _make_apk(apk, {"classes.dex": b"dex\n035\x00"})
    findings: list[dict] = []
    assert check_native(str(apk), findings, []) is None
    assert findings == []


def test_elf_arch_parsed(tmp_path):
    apk = tmp_path / "a.apk"
    # AArch64 = 0xB7
    so = _make_elf(0xB7, [b"hello"])
    _make_apk(apk, {"lib/arm64-v8a/libx.so": so})
    summary = check_native(str(apk), [], [])
    assert summary is not None
    assert "aarch64" in summary["arches"]
    assert summary["lib_count"] == 1


def test_native_root_detection(tmp_path):
    apk = tmp_path / "a.apk"
    so = _make_elf(0x28, [b"/system/bin/su", b"magisk"])
    _make_apk(apk, {"lib/armeabi-v7a/libnative.so": so})
    findings: list[dict] = []
    summary = check_native(str(apk), findings, [])
    assert summary is not None
    assert "magisk" in summary["root"]
    types = {f["type"] for f in findings}
    assert "native_root" in types
    root = next(f for f in findings if f["type"] == "native_root")
    assert root["color"] == "red"


def test_native_packer_detection(tmp_path):
    apk = tmp_path / "a.apk"
    so = _make_elf(0xB7, [b"libpairipcore"])
    _make_apk(apk, {"lib/arm64-v8a/libpairipcore.so": so})
    findings: list[dict] = []
    summary = check_native(str(apk), findings, [])
    assert summary is not None
    assert any("pairip" in h for h in summary["packer"])
    assert any(f["type"] == "native_packer" for f in findings)


def test_native_drm_detection(tmp_path):
    apk = tmp_path / "a.apk"
    so = _make_elf(0x3E, [b"widevine"])
    _make_apk(apk, {"lib/x86_64/libdrm.so": so})
    findings: list[dict] = []
    summary = check_native(str(apk), findings, [])
    assert summary is not None
    assert "widevine" in summary["drm"]
    assert any(f["type"] == "native_drm" for f in findings)


def test_jni_symbols_recorded(tmp_path):
    apk = tmp_path / "a.apk"
    so = _make_elf(0xB7, [b"JNI_OnLoad", b"RegisterNatives"])
    _make_apk(apk, {"lib/arm64-v8a/libjni.so": so})
    summary = check_native(str(apk), [], [])
    assert summary is not None
    assert "jni_onload" in summary["jni"]


def test_non_elf_so_tolerated(tmp_path):
    apk = tmp_path / "a.apk"
    _make_apk(apk, {"lib/arm64-v8a/libweird.so": b"not an elf file"})
    summary = check_native(str(apk), [], [])
    # No ELF parse, no markers → summary present but no arches.
    assert summary is not None
    assert summary["arches"] == []


def test_corrupt_zip_graceful(tmp_path):
    apk = tmp_path / "bad.apk"
    apk.write_bytes(b"not a zip")
    assert check_native(str(apk), [], []) is None
