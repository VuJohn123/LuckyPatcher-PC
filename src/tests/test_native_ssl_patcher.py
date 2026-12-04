"""Test NativeSSLUnpinPatcher — synthetic BoringSSL ELF fixtures.

Builds minimal but structurally valid 64-bit little-endian ELF ``.so`` files
(identity-mapped PT_LOAD, so file offset == virtual address) whose code section
references both the ``ssl_client`` and ``ssl_server`` verifier-name strings the
way BoringSSL's ``ssl_crypto_x509_session_verify_cert_chain`` does. The patcher
must overwrite the enclosing function's prologue with ``return true``, back up
the original, and be idempotent.
"""
import os
import struct
import tempfile

from patcher.native_ssl_patcher import (
    _PATCH_ARM64,
    _PATCH_X86,
    NativeSSLUnpinPatcher,
    _patch_elf,
)

_EM_AARCH64 = 0xB7
_EM_X86_64 = 0x3E

_CODE_OFF = 0x100
_STR1_OFF = 0x200   # "ssl_client\0"
_STR2_OFF = 0x210   # "ssl_server\0"
_TOTAL = 0x400


def _elf_header(machine: int) -> bytearray:
    buf = bytearray(_TOTAL)
    ident = b"\x7fELF" + bytes([2, 1, 1, 0]) + b"\x00" * 8
    buf[0:16] = ident
    struct.pack_into("<H", buf, 16, 1)            # e_type = ET_REL
    struct.pack_into("<H", buf, 18, machine)      # e_machine
    struct.pack_into("<I", buf, 20, 1)            # e_version
    struct.pack_into("<Q", buf, 24, 0)            # e_entry
    struct.pack_into("<Q", buf, 32, 64)           # e_phoff
    struct.pack_into("<Q", buf, 40, 0)            # e_shoff
    struct.pack_into("<I", buf, 48, 0)            # e_flags
    struct.pack_into("<H", buf, 52, 64)           # e_ehsize
    struct.pack_into("<H", buf, 54, 56)           # e_phentsize
    struct.pack_into("<H", buf, 56, 1)            # e_phnum
    # Program header: one PT_LOAD covering the whole file, vaddr == offset.
    struct.pack_into("<I", buf, 64, 1)            # p_type = PT_LOAD
    struct.pack_into("<I", buf, 68, 5)            # p_flags = R+X
    struct.pack_into("<Q", buf, 72, 0)            # p_offset
    struct.pack_into("<Q", buf, 80, 0)            # p_vaddr
    struct.pack_into("<Q", buf, 88, 0)            # p_paddr
    struct.pack_into("<Q", buf, 96, _TOTAL)       # p_filesz
    struct.pack_into("<Q", buf, 104, _TOTAL)      # p_memsz
    struct.pack_into("<Q", buf, 112, 0x1000)      # p_align
    return buf


def _arm64(ret_word: int = 0xD65F03C0) -> bytearray:
    buf = _elf_header(_EM_AARCH64)
    # A RET just before the function so the prologue boundary is detectable.
    struct.pack_into("<I", buf, _CODE_OFF - 4, ret_word)
    # adrp x0, #page(str1) ; add x0, x0, #off(str1)
    struct.pack_into("<I", buf, _CODE_OFF + 0, 0x90000000)
    struct.pack_into("<I", buf, _CODE_OFF + 4, 0x91000000 | (_STR1_OFF << 10))
    # adrp x1, #page(str2) ; add x1, x1, #off(str2)
    struct.pack_into("<I", buf, _CODE_OFF + 8, 0x90000001)
    struct.pack_into(
        "<I", buf, _CODE_OFF + 12, 0x91000000 | (_STR2_OFF << 10) | (1 << 5) | 1,
    )
    # Function-terminating RET.
    struct.pack_into("<I", buf, _CODE_OFF + 0x20, ret_word)
    buf[_STR1_OFF:_STR1_OFF + 11] = b"ssl_client\x00"
    buf[_STR2_OFF:_STR2_OFF + 11] = b"ssl_server\x00"
    return buf


def _x86() -> bytearray:
    buf = _elf_header(_EM_X86_64)
    struct.pack_into("<I", buf, _CODE_OFF - 4, 0x90909090)  # padding
    buf[_CODE_OFF:_CODE_OFF + 4] = b"\x55\x48\x89\xe5"      # push rbp; mov rbp,rsp
    # lea rax, [rip+disp] -> str1
    o = _CODE_OFF + 4
    buf[o:o + 3] = b"\x48\x8d\x05"
    struct.pack_into("<i", buf, o + 3, _STR1_OFF - (o + 7))
    # lea rax, [rip+disp] -> str2
    o2 = o + 7
    buf[o2:o2 + 3] = b"\x48\x8d\x05"
    struct.pack_into("<i", buf, o2 + 3, _STR2_OFF - (o2 + 7))
    buf[o2 + 7] = 0xC3                                     # ret
    buf[_STR1_OFF:_STR1_OFF + 11] = b"ssl_client\x00"
    buf[_STR2_OFF:_STR2_OFF + 11] = b"ssl_server\x00"
    return buf


def test_arm64_patches_prologue_and_is_idempotent():
    data = _arm64()
    assert _patch_elf(data) == 1
    assert bytes(data[_CODE_OFF:_CODE_OFF + 8]) == _PATCH_ARM64
    # Second pass finds nothing new.
    assert _patch_elf(data) == 0


def test_x86_patches_prologue_and_is_idempotent():
    data = _x86()
    assert _patch_elf(data) == 1
    assert bytes(data[_CODE_OFF:_CODE_OFF + 6]) == _PATCH_X86
    assert _patch_elf(data) == 0


def test_non_elf_is_untouched():
    data = bytearray(b"\x7fELF but not really a valid header at all" * 4)
    before = bytes(data)
    assert _patch_elf(data) == 0
    assert bytes(data) == before


def test_wrong_machine_is_untouched():
    data = _elf_header(0x28)  # EM_ARM (32-bit) — unsupported
    struct.pack_into("<I", data, _CODE_OFF, 0x90000000)
    before = bytes(data)
    assert _patch_elf(data) == 0
    assert bytes(data) == before


def test_single_string_is_untouched():
    data = _arm64()
    # Corrupt the second string so only one verifier name remains.
    data[_STR2_OFF:_STR2_OFF + 11] = b"xxxxxxxxxxx"
    before = bytes(data)
    assert _patch_elf(data) == 0
    assert bytes(data) == before


def test_end_to_end_patch_and_backup():
    with tempfile.TemporaryDirectory() as tmp:
        lib = os.path.join(tmp, "lib", "arm64-v8a")
        os.makedirs(lib)
        so = os.path.join(lib, "libflutter.so")
        original = bytes(_arm64())
        with open(so, "wb") as f:
            f.write(original)

        p = NativeSSLUnpinPatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() == 1

        with open(so, "rb") as f:
            patched = f.read()
        assert patched[_CODE_OFF:_CODE_OFF + 8] == _PATCH_ARM64

        backup = so + ".orig"
        assert os.path.exists(backup)
        with open(backup, "rb") as f:
            assert f.read() == original

        # Idempotent at the patcher level too.
        assert NativeSSLUnpinPatcher(tmp, log_callback=lambda *_: None).patch() == 0


def test_empty_dir_returns_zero():
    with tempfile.TemporaryDirectory() as tmp:
        assert NativeSSLUnpinPatcher(tmp, log_callback=lambda *_: None).patch() == 0


def test_non_boringssl_so_untouched():
    with tempfile.TemporaryDirectory() as tmp:
        lib = os.path.join(tmp, "lib", "x86_64")
        os.makedirs(lib)
        so = os.path.join(lib, "libplain.so")
        original = bytes(_elf_header(_EM_X86_64))  # valid ELF, no verifier strings
        with open(so, "wb") as f:
            f.write(original)
        assert NativeSSLUnpinPatcher(tmp, log_callback=lambda *_: None).patch() == 0
        with open(so, "rb") as f:
            assert f.read() == original
        assert not os.path.exists(so + ".orig")
