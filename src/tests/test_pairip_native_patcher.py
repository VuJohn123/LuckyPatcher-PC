"""Test PairIPNativePatcher — synthetic libpairipcore.so ELF fixtures.

Builds minimal but structurally valid 64-bit little-endian ELF ``.so`` files
(identity-mapped PT_LOAD, so file offset == virtual address) that carry a
``.dynsym`` / ``.dynstr`` exporting a PairIP-looking check symbol. The patcher
must overwrite that function's prologue with ``return true``, back up the
original, and be idempotent — and must leave anything it cannot confidently
identify untouched.
"""
import os
import struct
import tempfile

from patcher.native_ssl_patcher import _PATCH_ARM64, _PATCH_X86
from patcher.pairip_native_patcher import (
    PairIPNativePatcher,
    _patch_lib,
    is_enabled,
)

_EM_AARCH64 = 0xB7
_EM_X86_64 = 0x3E

_CODE_OFF = 0x80
_STRTAB_OFF = 0x100
_DYNSYM_OFF = 0x140
_SH_OFF = 0x200
_TOTAL = 0x400

_SYM_NAME = b"Java_com_pairip_SignatureCheck_verify\x00"


def _elf_header(machine: int) -> bytearray:
    buf = bytearray(_TOTAL)
    buf[0:16] = b"\x7fELF" + bytes([2, 1, 1, 0]) + b"\x00" * 8
    struct.pack_into("<H", buf, 16, 1)            # e_type = ET_REL
    struct.pack_into("<H", buf, 18, machine)      # e_machine
    struct.pack_into("<I", buf, 20, 1)            # e_version
    struct.pack_into("<Q", buf, 32, 64)           # e_phoff
    struct.pack_into("<Q", buf, 40, _SH_OFF)      # e_shoff
    struct.pack_into("<H", buf, 52, 64)           # e_ehsize
    struct.pack_into("<H", buf, 54, 56)           # e_phentsize
    struct.pack_into("<H", buf, 56, 1)            # e_phnum
    struct.pack_into("<H", buf, 58, 64)           # e_shentsize
    struct.pack_into("<H", buf, 60, 3)            # e_shnum
    # Program header: one PT_LOAD covering the whole file, vaddr == offset.
    struct.pack_into("<I", buf, 64, 1)            # p_type = PT_LOAD
    struct.pack_into("<I", buf, 68, 5)            # p_flags = R+X
    struct.pack_into("<Q", buf, 72, 0)            # p_offset
    struct.pack_into("<Q", buf, 80, 0)            # p_vaddr
    struct.pack_into("<Q", buf, 96, _TOTAL)       # p_filesz
    struct.pack_into("<Q", buf, 104, _TOTAL)      # p_memsz
    struct.pack_into("<Q", buf, 112, 0x1000)      # p_align
    return buf


def _with_symbol(machine: int, sym_name: bytes = _SYM_NAME) -> bytearray:
    buf = _elf_header(machine)
    # .dynstr: leading NUL + name.
    buf[_STRTAB_OFF] = 0
    buf[_STRTAB_OFF + 1:_STRTAB_OFF + 1 + len(sym_name)] = sym_name
    str_size = 1 + len(sym_name)

    # .dynsym: null symbol (24 bytes) + one defined FUNC symbol.
    sym = _DYNSYM_OFF + 24
    struct.pack_into("<I", buf, sym, 1)           # st_name -> name in dynstr
    struct.pack_into("<B", buf, sym + 4, 0x12)    # st_info = GLOBAL|FUNC
    struct.pack_into("<H", buf, sym + 6, 1)       # st_shndx = defined
    struct.pack_into("<Q", buf, sym + 8, _CODE_OFF)  # st_value = code vaddr
    struct.pack_into("<Q", buf, sym + 16, 0x20)   # st_size

    # Section headers: [0] null, [1] .dynsym, [2] .dynstr.
    # .dynsym header at _SH_OFF + 64.
    d = _SH_OFF + 64
    struct.pack_into("<I", buf, d + 4, 11)        # sh_type = SHT_DYNSYM
    struct.pack_into("<Q", buf, d + 0x18, _DYNSYM_OFF)  # sh_offset
    struct.pack_into("<Q", buf, d + 0x20, 48)     # sh_size (2 symbols)
    struct.pack_into("<I", buf, d + 0x28, 2)      # sh_link -> .dynstr
    struct.pack_into("<Q", buf, d + 0x38, 24)     # sh_entsize
    # .dynstr header at _SH_OFF + 128.
    s = _SH_OFF + 128
    struct.pack_into("<I", buf, s + 4, 3)         # sh_type = SHT_STRTAB
    struct.pack_into("<Q", buf, s + 0x18, _STRTAB_OFF)  # sh_offset
    struct.pack_into("<Q", buf, s + 0x20, str_size)     # sh_size

    # A distinguishable prologue at the check function (patched in place).
    struct.pack_into("<I", buf, _CODE_OFF, 0x00000000)
    return buf


def test_is_enabled_default_off(monkeypatch):
    monkeypatch.delenv("LP_PAIRIP_NATIVE", raising=False)
    assert is_enabled() is False
    monkeypatch.setenv("LP_PAIRIP_NATIVE", "1")
    assert is_enabled() is True


def test_arm64_patches_export_and_is_idempotent():
    data = _with_symbol(_EM_AARCH64)
    assert _patch_lib(data) == 1
    assert bytes(data[_CODE_OFF:_CODE_OFF + 8]) == _PATCH_ARM64
    assert _patch_lib(data) == 0  # idempotent


def test_x86_patches_export_and_is_idempotent():
    data = _with_symbol(_EM_X86_64)
    assert _patch_lib(data) == 1
    assert bytes(data[_CODE_OFF:_CODE_OFF + 6]) == _PATCH_X86
    assert _patch_lib(data) == 0


def test_non_check_symbol_is_untouched():
    # A symbol name with no check-like fragment must be left alone.
    data = _with_symbol(_EM_AARCH64, b"Java_com_example_foo_bar\x00")
    before = bytes(data)
    assert _patch_lib(data) == 0
    assert bytes(data) == before


def test_end_to_end_patch_and_backup(monkeypatch):
    monkeypatch.setenv("LP_PAIRIP_NATIVE", "1")
    with tempfile.TemporaryDirectory() as tmp:
        lib = os.path.join(tmp, "lib", "arm64-v8a")
        os.makedirs(lib)
        so = os.path.join(lib, "libpairipcore.so")
        original = bytes(_with_symbol(_EM_AARCH64))
        with open(so, "wb") as f:
            f.write(original)

        assert PairIPNativePatcher(tmp, log_callback=lambda *_: None).patch() == 1

        with open(so, "rb") as f:
            patched = f.read()
        assert patched[_CODE_OFF:_CODE_OFF + 8] == _PATCH_ARM64

        backup = so + ".orig"
        assert os.path.exists(backup)
        with open(backup, "rb") as f:
            assert f.read() == original

        # Idempotent at the patcher level too.
        assert PairIPNativePatcher(tmp, log_callback=lambda *_: None).patch() == 0


def test_disabled_is_noop(monkeypatch):
    monkeypatch.delenv("LP_PAIRIP_NATIVE", raising=False)
    with tempfile.TemporaryDirectory() as tmp:
        lib = os.path.join(tmp, "lib", "arm64-v8a")
        os.makedirs(lib)
        so = os.path.join(lib, "libpairipcore.so")
        original = bytes(_with_symbol(_EM_AARCH64))
        with open(so, "wb") as f:
            f.write(original)
        assert PairIPNativePatcher(tmp, log_callback=lambda *_: None).patch() == 0
        with open(so, "rb") as f:
            assert f.read() == original
        assert not os.path.exists(so + ".orig")


def test_empty_dir_returns_zero(monkeypatch):
    monkeypatch.setenv("LP_PAIRIP_NATIVE", "1")
    with tempfile.TemporaryDirectory() as tmp:
        assert PairIPNativePatcher(tmp, log_callback=lambda *_: None).patch() == 0
