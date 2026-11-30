"""Test unpacker/repack.py + dex_carve.py — pure, no hardware."""
from __future__ import annotations

import struct
import zipfile

import pytest

from unpacker.base import DexDump, dex_declared_size, is_valid_dex
from unpacker.dex_carve import carve_dex_from_buffer, collect_dumps
from unpacker.repack import repack_apk


# ============================================================
# Helpers — build a minimal but structurally valid dex header
# ============================================================
def make_dex(payload_marker: bytes = b"ABCD", version: int = 35) -> bytes:
    """Build a buffer with a valid 0x70-byte DEX header + payload."""
    header = bytearray(0x70)
    header[0:8] = b"dex\n" + f"{version:03d}".encode() + b"\x00"
    # signature (0x0C..0x20) left zero — not validated here.
    body = payload_marker
    file_size = 0x70 + len(body)
    struct.pack_into("<I", header, 0x20, file_size)   # file_size
    struct.pack_into("<I", header, 0x24, 0x70)        # header_size
    struct.pack_into("<I", header, 0x28, 0x12345678)  # endian_tag
    return bytes(header) + body


def make_fake_apk(path: str, dex_names: list[str]) -> None:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("AndroidManifest.xml", b"<manifest/>")
        for name in dex_names:
            z.writestr(name, b"OLD-DATA")
        z.writestr("META-INF/CERT.RSA", b"sig")
        z.writestr("META-INF/MANIFEST.MF", b"mf")
        z.writestr("res/layout/main.xml", b"<x/>")


# ============================================================
# is_valid_dex / dex_declared_size
# ============================================================
class TestDexValidation:
    def test_valid(self):
        assert is_valid_dex(make_dex())

    def test_too_small(self):
        assert not is_valid_dex(b"dex\n035\x00")

    def test_bad_magic(self):
        bad = bytearray(make_dex())
        bad[0] = 0x00
        assert not is_valid_dex(bytes(bad))

    def test_bad_version_digit(self):
        bad = bytearray(make_dex())
        bad[4] = 0x41  # 'A', not a digit
        assert not is_valid_dex(bytes(bad))

    def test_bad_header_size(self):
        bad = bytearray(make_dex())
        struct.pack_into("<I", bad, 0x24, 0x10)
        assert not is_valid_dex(bytes(bad))

    def test_bad_endian(self):
        bad = bytearray(make_dex())
        struct.pack_into("<I", bad, 0x28, 0xDEADBEEF)
        assert not is_valid_dex(bytes(bad))

    def test_declared_size(self):
        assert dex_declared_size(make_dex(b"XY")) == 0x70 + 2

    def test_declared_size_non_dex(self):
        assert dex_declared_size(b"not a dex") == 0


# ============================================================
# carve_dex_from_buffer
# ============================================================
class TestCarve:
    def test_single_embedded(self):
        buf = b"JUNKJUNK" + make_dex(b"HELLO") + b"TRAILING"
        dumps = carve_dex_from_buffer(buf)
        assert len(dumps) == 1
        assert dumps[0].data.startswith(b"dex\n")
        assert dumps[0].offset == 8

    def test_multiple_embedded(self):
        buf = make_dex(b"ONE") + b"gap" + make_dex(b"TWO")
        dumps = carve_dex_from_buffer(buf)
        assert len(dumps) == 2

    def test_dedup_identical(self):
        d = make_dex(b"SAME")
        dumps = carve_dex_from_buffer(d + d)
        assert len(dumps) == 1

    def test_truncates_to_declared(self):
        buf = make_dex(b"AB") + b"EXTRA-BYTES"
        dumps = carve_dex_from_buffer(buf)
        assert len(dumps) == 1
        assert len(dumps[0].data) == 0x70 + 2

    def test_empty(self):
        assert carve_dex_from_buffer(b"") == []


# ============================================================
# collect_dumps
# ============================================================
class TestCollect:
    def test_whole_dex_buffers(self):
        out = collect_dumps([make_dex(b"A"), make_dex(b"B")])
        assert len(out) == 2
        assert [d.index for d in out] == [0, 1]

    def test_carves_non_dex_buffer(self):
        out = collect_dumps([b"xx" + make_dex(b"Z")])
        assert len(out) == 1

    def test_dedup_across_buffers(self):
        d = make_dex(b"DUP")
        out = collect_dumps([d, d])
        assert len(out) == 1

    def test_skips_garbage(self):
        assert collect_dumps([b"garbage", b""]) == []


# ============================================================
# repack_apk
# ============================================================
class TestRepack:
    def test_replaces_dex(self, tmp_path):
        src = str(tmp_path / "in.apk")
        out = str(tmp_path / "out.apk")
        make_fake_apk(src, ["classes.dex", "classes2.dex"])
        dumps = [DexDump(data=make_dex(b"NEW1")), DexDump(data=make_dex(b"NEW2"))]
        repack_apk(src, dumps, out, log_callback=lambda *_: None)
        with zipfile.ZipFile(out) as z:
            names = z.namelist()
            assert "classes.dex" in names
            assert "classes2.dex" in names
            assert z.read("classes.dex").startswith(b"dex\n")
            # old signature dropped
            assert "META-INF/CERT.RSA" not in names
            # other entries kept
            assert "res/layout/main.xml" in names
            assert "AndroidManifest.xml" in names

    def test_no_valid_dex_raises(self, tmp_path):
        src = str(tmp_path / "in.apk")
        out = str(tmp_path / "out.apk")
        make_fake_apk(src, ["classes.dex"])
        with pytest.raises(ValueError):
            repack_apk(src, [DexDump(data=b"garbage")], out,
                       log_callback=lambda *_: None)

    def test_missing_original_raises(self, tmp_path):
        out = str(tmp_path / "out.apk")
        with pytest.raises(FileNotFoundError):
            repack_apk(str(tmp_path / "nope.apk"),
                       [DexDump(data=make_dex())], out,
                       log_callback=lambda *_: None)

    def test_single_dex_named_classes(self, tmp_path):
        src = str(tmp_path / "in.apk")
        out = str(tmp_path / "out.apk")
        make_fake_apk(src, ["classes.dex", "classes2.dex", "classes3.dex"])
        repack_apk(src, [DexDump(data=make_dex(b"ONLY"))], out,
                   log_callback=lambda *_: None)
        with zipfile.ZipFile(out) as z:
            names = z.namelist()
            assert "classes.dex" in names
            assert "classes2.dex" not in names
