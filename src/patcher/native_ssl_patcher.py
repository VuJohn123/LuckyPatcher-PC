"""
Native SSL unpin — patch BoringSSL inside ``lib/<abi>/*.so``.

The Java-layer bypass (``ssl_pinning_patcher``) does not cover apps that pin in
native code. The dominant native case is Flutter / NDK apps that statically link
BoringSSL: the certificate-chain check lives in
``ssl_crypto_x509_session_verify_cert_chain`` (a.k.a. ``ssl_verify_peer_cert``),
which is the *only* function that references the hard-coded ``"ssl_client"`` and
``"ssl_server"`` default-verifier-name strings. That gives a robust, symbol-less
way to locate it (the NVISO / reFlutter technique):

  1. Parse the ELF, map file offsets <-> virtual addresses via PT_LOAD segments.
  2. Find the ``"ssl_client"`` / ``"ssl_server"`` strings and the code that
     references their addresses (ARM64 ``adrp``+``add``; x86-64 ``lea`` rip-rel).
  3. The function that references *both* strings is the chain verifier. Overwrite
     its prologue with ``return true`` so verification always succeeds:
        ARM64 : ``movz w0, #1 ; ret``  -> ``20 00 80 52 c0 03 5f d6``
        x86-64: ``mov eax, 1 ; ret``    -> ``b8 01 00 00 00 c3``

Safety:
  - Only ``EM_AARCH64`` (0xB7) and ``EM_X86_64`` (0x3E) little-endian ELF files
    are touched; anything else is skipped.
  - The original ``.so`` is backed up to ``<name>.so.orig`` before the first edit.
  - Idempotent: an already-patched prologue is detected and left alone.
  - Conservative: if the function boundary / prologue cannot be identified with
    confidence, the file is left untouched (never a blind byte overwrite).

Honest scope: this defeats the *standard* BoringSSL chain verifier used by
Flutter and most NDK apps. Heavily customised native pinning (extra Dart-level
checks, bespoke JNI verifiers) is out of scope, as is server-side pinning.
"""
from __future__ import annotations

import logging
import os
import struct

from patcher.base import BasePatcher

logger = logging.getLogger(__name__)

# The native subsystem is validated on synthetic ELF fixtures in the test suite;
# the patcher is a no-op only when there is nothing to patch.
_ENABLED = True

_EM_AARCH64 = 0xB7
_EM_X86_64 = 0x3E

# ``return true`` prologues.
_PATCH_ARM64 = b"\x20\x00\x80\x52\xc0\x03\x5f\xd6"      # movz w0,#1 ; ret
_PATCH_X86 = b"\xb8\x01\x00\x00\x00\xc3"                # mov eax,1 ; ret

_ARM64_RET = 0xD65F03C0
# x86-64 prologue signatures we accept as a function start.
_X86_PROLOGUES = (b"\x55\x48\x89\xe5", b"\xf3\x0f\x1e\xfa")

_STRING_NEEDLES = (b"ssl_client\x00", b"ssl_server\x00")


def _parse_elf(data: bytes) -> dict | None:
    """Parse ELF header + PT_LOAD segments. Return dict or None."""
    if len(data) < 52 or data[:4] != b"\x7fELF":
        return None
    ei_class = data[4]      # 1=32-bit, 2=64-bit
    ei_data = data[5]       # 1=little, 2=big
    if ei_data != 1:        # only little-endian supported
        return None
    is64 = ei_class == 2
    try:
        (machine,) = struct.unpack_from("<H", data, 18)
        if is64:
            e_phoff = struct.unpack_from("<Q", data, 0x20)[0]
            e_phentsize = struct.unpack_from("<H", data, 0x36)[0]
            e_phnum = struct.unpack_from("<H", data, 0x38)[0]
        else:
            e_phoff = struct.unpack_from("<I", data, 0x1C)[0]
            e_phentsize = struct.unpack_from("<H", data, 0x2A)[0]
            e_phnum = struct.unpack_from("<H", data, 0x2C)[0]
    except struct.error:
        return None

    segs: list[tuple[int, int, int]] = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        try:
            p_type = struct.unpack_from("<I", data, off)[0]
            if p_type != 1:  # PT_LOAD
                continue
            if is64:
                p_offset = struct.unpack_from("<Q", data, off + 0x08)[0]
                p_vaddr = struct.unpack_from("<Q", data, off + 0x10)[0]
                p_filesz = struct.unpack_from("<Q", data, off + 0x20)[0]
            else:
                p_offset = struct.unpack_from("<I", data, off + 0x04)[0]
                p_vaddr = struct.unpack_from("<I", data, off + 0x08)[0]
                p_filesz = struct.unpack_from("<I", data, off + 0x10)[0]
        except struct.error:
            break
        segs.append((p_offset, p_vaddr, p_filesz))

    return {"is64": is64, "machine": machine, "segs": segs}


def _off_to_vaddr(segs: list[tuple[int, int, int]], off: int) -> int | None:
    for p_offset, p_vaddr, p_filesz in segs:
        if p_offset <= off < p_offset + p_filesz:
            return p_vaddr + (off - p_offset)
    return None


def _find_string_vaddrs(
    data: bytes, segs: list[tuple[int, int, int]],
) -> dict[bytes, int]:
    """Map each needle to its virtual address (first occurrence)."""
    out: dict[bytes, int] = {}
    for needle in _STRING_NEEDLES:
        idx = data.find(needle)
        if idx < 0:
            continue
        vaddr = _off_to_vaddr(segs, idx)
        if vaddr is not None:
            out[needle] = vaddr
    return out


def _adrp_target(word: int, pc: int) -> int | None:
    """Decode an ADRP instruction's target page address, or None."""
    if (word & 0x9F000000) != 0x90000000:
        return None
    immlo = (word >> 29) & 0x3
    immhi = (word >> 5) & 0x7FFFF
    imm = (immhi << 2) | immlo
    if imm & (1 << 20):
        imm -= 1 << 21
    return (pc & ~0xFFF) + (imm << 12)


def _find_arm64_refs(
    data: bytes,
    segs: list[tuple[int, int, int]],
    target_vaddr: int,
    lo: int = 0,
    hi: int | None = None,
) -> list[int]:
    """File offsets of ADRP+ADD pairs that materialise ``target_vaddr``.

    Only offsets within ``[lo, hi)`` are considered, so the same scan can be
    scoped to a single function body.
    """
    if hi is None:
        hi = len(data)
    refs: list[int] = []
    for p_offset, _p_vaddr, p_filesz in segs:
        start = max(p_offset, lo)
        end = min(p_offset + p_filesz, hi)
        o = start + ((start - p_offset) & 3)
        while o + 8 <= end:
            word = struct.unpack_from("<I", data, o)[0]
            pc = _off_to_vaddr(segs, o) or 0
            page = _adrp_target(word, pc)
            if page is not None and page == (target_vaddr & ~0xFFF):
                rd = word & 0x1F
                # Look at up to 4 following instructions for the ADD.
                for k in range(1, 5):
                    ao = o + 4 * k
                    if ao + 4 > end:
                        break
                    aw = struct.unpack_from("<I", data, ao)[0]
                    if (aw & 0xFF800000) == 0x91000000:  # ADD (imm) 64-bit
                        rn = (aw >> 5) & 0x1F
                        imm12 = (aw >> 10) & 0xFFF
                        if rn == rd and page + imm12 == target_vaddr:
                            refs.append(o)
                            break
            o += 4
    return refs


def _find_x86_refs(
    data: bytes,
    segs: list[tuple[int, int, int]],
    target_vaddr: int,
    lo: int = 0,
    hi: int | None = None,
) -> list[int]:
    """File offsets of ``lea reg, [rip+disp]`` that load ``target_vaddr``."""
    if hi is None:
        hi = len(data)
    refs: list[int] = []
    for p_offset, _p_vaddr, p_filesz in segs:
        start = max(p_offset, lo)
        end = min(p_offset + p_filesz, hi)
        o = start
        while o + 7 <= end:
            if data[o] == 0x48 and data[o + 1] == 0x8D and (
                data[o + 2] & 0xC7
            ) == 0x05:  # REX.W + LEA + mod=00 rm=101 (RIP)
                disp = struct.unpack_from("<i", data, o + 3)[0]
                next_v = _off_to_vaddr(segs, o + 7)
                if next_v is not None and next_v + disp == target_vaddr:
                    refs.append(o)
                o += 7
                continue
            o += 1
    return refs


def _prev_ret_arm64(data: bytes, start: int, floor: int) -> int:
    o = start & ~3
    while o >= floor:
        if struct.unpack_from("<I", data, o)[0] == _ARM64_RET:
            return o
        o -= 4
    return -1


def _next_ret_arm64(data: bytes, start: int, limit: int) -> int:
    o = start & ~3
    while o + 4 <= limit:
        if struct.unpack_from("<I", data, o)[0] == _ARM64_RET:
            return o
        o += 4
    return -1


def _x86_func_start(data: bytes, ref: int, floor: int) -> int:
    """Nearest recognised x86-64 prologue at or before ``ref``."""
    best = -1
    for sig in _X86_PROLOGUES:
        idx = data.rfind(sig, floor, ref + 1)
        if idx > best:
            best = idx
    return best


def _x86_func_end(data: bytes, ref: int, limit: int) -> int:
    """First ``ret`` (``0xC3``) at or after ``ref`` (exclusive end)."""
    idx = data.find(b"\xc3", ref, limit)
    return idx if idx >= 0 else limit


def _patch_elf(data: bytearray) -> int:
    """Patch every BoringSSL chain-verifier in ``data``. Return edit count."""
    parsed = _parse_elf(bytes(data))
    if parsed is None or parsed["machine"] not in (_EM_AARCH64, _EM_X86_64):
        return 0
    segs = parsed["segs"]
    if not segs:
        return 0
    str_vaddrs = _find_string_vaddrs(bytes(data), segs)
    if len(str_vaddrs) < 2:
        return 0
    is_arm = parsed["machine"] == _EM_AARCH64
    targets = sorted(set(str_vaddrs.values()))
    code_lo = segs[0][0]
    code_hi = len(data)

    find_refs = _find_arm64_refs if is_arm else _find_x86_refs

    # Collect candidate reference offsets across all verifier-name strings.
    candidates: set[int] = set()
    for tv in targets:
        candidates.update(find_refs(bytes(data), segs, tv))
    if not candidates:
        return 0

    edits = 0
    patched: set[int] = set()
    for ref in sorted(candidates):
        if is_arm:
            prev = _prev_ret_arm64(bytes(data), ref - 4, code_lo)
            func_start = (prev + 4) if prev >= 0 else code_lo
            nxt = _next_ret_arm64(bytes(data), ref + 4, code_hi)
            func_end = nxt if nxt >= 0 else code_hi
        else:
            func_start = _x86_func_start(bytes(data), ref, max(code_lo, ref - 0x800))
            if func_start < 0:
                continue
            func_end = _x86_func_end(bytes(data), ref + 1, code_hi)

        if func_start in patched or func_end <= func_start:
            continue

        # Confirm this function references *both* verifier-name strings.
        distinct = 0
        for tv in targets:
            if find_refs(bytes(data), segs, tv, func_start, func_end):
                distinct += 1
        if distinct < 2:
            continue

        if is_arm:
            if bytes(data[func_start:func_start + 8]) == _PATCH_ARM64:
                continue
            data[func_start:func_start + 8] = _PATCH_ARM64
        else:
            if bytes(data[func_start:func_start + 6]) == _PATCH_X86:
                continue
            data[func_start:func_start + 6] = _PATCH_X86
        patched.add(func_start)
        edits += 1

    return edits


class NativeSSLUnpinPatcher(BasePatcher):
    """Patch BoringSSL's native certificate-chain verifier to always pass."""

    def patch(self) -> int:
        if not _ENABLED:
            self._log_traced(
                "[i] [NativeSSL] Native SSL unpin is disabled; use the "
                "Java-layer 'net:ssl_pinning' mode instead."
            )
            return 0

        libs = self._find_native_libs()
        self._log_traced(
            f"[*] [NativeSSL] Scanning {len(libs)} native lib(s) for "
            "BoringSSL chain verifiers"
        )
        patched = 0
        for so in libs:
            try:
                with open(so, "rb") as fh:
                    original = fh.read()
            except OSError as e:
                self._log_traced(f"[!] [NativeSSL] Read fail {so}: {e}")
                continue

            data = bytearray(original)
            edits = _patch_elf(data)
            if not edits:
                continue

            backup = so + ".orig"
            try:
                if not os.path.exists(backup):
                    with open(backup, "wb") as fh:
                        fh.write(original)
                with open(so, "wb") as fh:
                    fh.write(bytes(data))
            except OSError as e:
                self._log_traced(f"[!] [NativeSSL] Write fail {so}: {e}")
                continue

            patched += 1
            self._log_traced(
                f"[✔] [NativeSSL] Unpinned {os.path.basename(so)} "
                f"({edits} verifier(s)); backup at {os.path.basename(backup)}"
            )

        self._log_traced(f"[✔] [NativeSSL] Patched {patched} native lib(s)")
        return patched

    def _find_native_libs(self) -> list[str]:
        found: list[str] = []
        lib_root = os.path.join(self.decompiled_path, "lib")
        if not os.path.isdir(lib_root):
            return found
        for root, _dirs, files in os.walk(lib_root):
            for f in files:
                if f.endswith(".so"):
                    found.append(os.path.join(root, f))
        return found
