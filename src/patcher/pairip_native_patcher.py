"""
Experimental native PairIP bypass — patch ``lib/<abi>/libpairipcore.so``.

EXPERIMENTAL / BEST-EFFORT / GATED
==================================
The static tier (:class:`patcher.pairip_patcher.PairIPPatcher`) covers the
Java + manifest layer of Google's *Automatic Integrity Protection* (PairIP).
The advanced variant additionally ships a **native VM** in
``libpairipcore.so`` that runs the real integrity / signature checks. That VM
is heavily obfuscated and version-specific; there is no stable, documented
symbol to hook the way BoringSSL exposes ``ssl_client`` / ``ssl_server``.

So this patcher is deliberately conservative and honest:

  * It is **off by default** and only runs when ``LP_PAIRIP_NATIVE=1`` (set
    the env var to opt in). This keeps an experimental, possibly-incomplete
    transformation out of normal builds.
  * It locates ``libpairipcore.so`` for every ABI, backs the original up to
    ``<name>.so.orig`` before the first edit, and is idempotent.
  * It enumerates the ELF **dynamic symbol table** and, *only if* it finds an
    exported function whose name looks like a PairIP check
    (``*signature*`` / ``*integrity*`` / ``*license*`` / ``*verify*`` /
    ``*check*`` inside a pairip library), overwrites that function's prologue
    with ``return true`` — the same proven technique used by
    :mod:`patcher.native_ssl_patcher`. Supported ABIs: ARM64
    (``movz w0,#1;ret``), x86-64 / x86 (``mov eax,1;ret``), and ARM32
    (Thumb ``movs r0,#1;bx lr`` or ARM ``mov r0,#1;bx lr``, chosen by the
    symbol's Thumb bit).
  * If nothing can be identified with confidence, it leaves the library
    **untouched** and says so. No blind byte overwrite, ever.

Environment knobs (all optional):
  * ``LP_PAIRIP_NATIVE=1`` — enable (off by default).
  * ``LP_PAIRIP_NATIVE=2`` — **dry-run**: report what *would* be patched,
    write nothing.
  * ``LP_PAIRIP_SYMBOL_RE`` — override the check-name regex (research use).

Honest limit: this does **not** defeat PairIP's server-side attestation (the
Play-side verdict remains authoritative), and a future PairIP that strips
symbols or renames its checks will simply be a no-op here. Treat a successful
native patch as a convenience, not a guarantee.
"""
from __future__ import annotations

import contextlib
import logging
import os
import re
import struct

from patcher.native_ssl_patcher import (
    _EM_AARCH64,
    _EM_X86_64,
    _PATCH_ARM64,
    _PATCH_X86,
    _parse_elf,
)

logger = logging.getLogger(__name__)

NATIVE_PAIRIP_LIB = "libpairipcore.so"

# 32-bit ABIs (not defined in native_ssl_patcher, which is 64-bit only).
_EM_ARM = 0x28
_EM_386 = 0x03

# ARM32 ``return true`` prologues (Thumb vs ARM, selected by st_value bit 0).
_PATCH_ARM32_THUMB = b"\x01\x20\x70\x47"                    # movs r0,#1 ; bx lr
_PATCH_ARM32_ARM = b"\x01\x00\xa0\xe3\x1e\xff\x2f\xe1"    # mov r0,#1 ; bx lr

# Exported-symbol name fragments that look like a PairIP integrity check.
_DEFAULT_SYMBOL_RE = r"(signature|integrity|license|verify|check)"
_CHECK_NAME_RE = re.compile(_DEFAULT_SYMBOL_RE, re.IGNORECASE)

_SHT_DYNSYM = 11


def _check_re() -> re.Pattern:
    """Check-name regex, overridable via ``LP_PAIRIP_SYMBOL_RE`` (research)."""
    override = os.environ.get("LP_PAIRIP_SYMBOL_RE", "").strip()
    if override and override != _DEFAULT_SYMBOL_RE:
        try:
            return re.compile(override, re.IGNORECASE)
        except re.error:
            logger.warning("Bad LP_PAIRIP_SYMBOL_RE; using default")
    return _CHECK_NAME_RE


def is_enabled() -> bool:
    """Native PairIP is experimental — opt in via ``LP_PAIRIP_NATIVE=1``."""
    return os.environ.get("LP_PAIRIP_NATIVE", "").strip() in (
        "1", "2", "true", "yes",
    )


def is_dry_run() -> bool:
    """``LP_PAIRIP_NATIVE=2`` → report only, never write."""
    return os.environ.get("LP_PAIRIP_NATIVE", "").strip() == "2"


def _vaddr_to_off(segs: list[tuple[int, int, int]], vaddr: int) -> int | None:
    for p_offset, p_vaddr, p_filesz in segs:
        if p_vaddr <= vaddr < p_vaddr + p_filesz:
            return p_offset + (vaddr - p_vaddr)
    return None


def _iter_dynsym_names(data: bytes, parsed: dict) -> list[int]:
    """Return ``st_value`` (vaddr) of defined exported symbols.

    Walks the section headers to find ``.dynsym`` (SHT_DYNSYM) and its linked
    ``.dynstr``. Returns the value of every defined (non-zero section index)
    symbol with a non-empty name.
    """
    is64 = parsed["is64"]
    if is64:
        e_shoff = struct.unpack_from("<Q", data, 0x28)[0]
        e_shentsize = struct.unpack_from("<H", data, 0x3A)[0]
        e_shnum = struct.unpack_from("<H", data, 0x3C)[0]
    else:
        e_shoff = struct.unpack_from("<I", data, 0x20)[0]
        e_shentsize = struct.unpack_from("<H", data, 0x2E)[0]
        e_shnum = struct.unpack_from("<H", data, 0x30)[0]
    if e_shoff == 0 or e_shentsize == 0 or e_shnum == 0:
        return []

    def _sh(i: int):
        off = e_shoff + i * e_shentsize
        if is64:
            sh_type = struct.unpack_from("<I", data, off + 4)[0]
            sh_offset = struct.unpack_from("<Q", data, off + 0x18)[0]
            sh_size = struct.unpack_from("<Q", data, off + 0x20)[0]
            sh_link = struct.unpack_from("<I", data, off + 0x28)[0]
            sh_entsize = struct.unpack_from("<Q", data, off + 0x38)[0]
        else:
            sh_type = struct.unpack_from("<I", data, off + 4)[0]
            sh_offset = struct.unpack_from("<I", data, off + 0x10)[0]
            sh_size = struct.unpack_from("<I", data, off + 0x14)[0]
            sh_link = struct.unpack_from("<I", data, off + 0x18)[0]
            sh_entsize = struct.unpack_from("<I", data, off + 0x24)[0]
        return sh_type, sh_offset, sh_size, sh_link, sh_entsize

    values: list[int] = []
    for i in range(e_shnum):
        try:
            sh_type, sh_offset, sh_size, sh_link, sh_entsize = _sh(i)
        except struct.error:
            break
        if sh_type != _SHT_DYNSYM or sh_entsize == 0:
            continue
        try:
            _t, str_off, str_size, _l, _e = _sh(sh_link)
        except struct.error:
            continue
        dynstr = data[str_off:str_off + str_size]
        count = sh_size // sh_entsize
        for j in range(count):
            sym = sh_offset + j * sh_entsize
            try:
                st_name = struct.unpack_from("<I", data, sym)[0]
                if is64:
                    st_shndx = struct.unpack_from("<H", data, sym + 6)[0]
                    st_value = struct.unpack_from("<Q", data, sym + 8)[0]
                else:
                    st_value = struct.unpack_from("<I", data, sym + 4)[0]
                    st_shndx = struct.unpack_from("<H", data, sym + 14)[0]
            except struct.error:
                break
            if st_name == 0 or st_shndx == 0 or st_value == 0:
                continue
            end = dynstr.find(b"\x00", st_name)
            if end < 0:
                continue
            name = dynstr[st_name:end].decode("latin-1", "ignore")
            if name and _check_re().search(name):
                values.append(st_value)
    return values


def _patch_for(machine: int, vaddr: int) -> tuple[bytes, int]:
    """Return ``(patch_bytes, aligned_vaddr)`` for a symbol on ``machine``."""
    if machine == _EM_AARCH64:
        return _PATCH_ARM64, vaddr
    if machine in (_EM_X86_64, _EM_386):
        return _PATCH_X86, vaddr
    # ARM32: bit 0 of st_value selects Thumb vs ARM.
    if vaddr & 1:
        return _PATCH_ARM32_THUMB, vaddr & ~1
    return _PATCH_ARM32_ARM, vaddr


def _patch_lib(data: bytearray) -> int:
    """Patch every identifiable PairIP check export. Return edit count."""
    parsed = _parse_elf(bytes(data))
    if parsed is None or parsed["machine"] not in (
        _EM_AARCH64, _EM_X86_64, _EM_ARM, _EM_386,
    ):
        return 0
    segs = parsed["segs"]
    if not segs:
        return 0
    machine = parsed["machine"]

    edits = 0
    for vaddr in _iter_dynsym_names(bytes(data), parsed):
        patch, off_v = _patch_for(machine, vaddr)
        off = _vaddr_to_off(segs, off_v)
        if off is None or off + len(patch) > len(data):
            continue
        if bytes(data[off:off + len(patch)]) == patch:
            continue  # already patched (idempotent)
        data[off:off + len(patch)] = patch
        edits += 1
    return edits


class PairIPNativePatcher:
    """Best-effort native PairIP bypass (experimental, env-gated).

    Not a BasePatcher mode — invoked by :class:`PairIPPatcher` after the static
    tier when ``LP_PAIRIP_NATIVE=1``. Kept as a plain helper so it never runs
    unless explicitly opted in.
    """

    def __init__(self, decompiled_path, log_callback=print):
        self.decompiled_path = decompiled_path
        self.log = log_callback

    def _log(self, msg: str) -> None:
        with contextlib.suppress(Exception):
            self.log(msg)

    def _find_libs(self) -> list[str]:
        found: list[str] = []
        lib_root = os.path.join(self.decompiled_path, "lib")
        if not os.path.isdir(lib_root):
            return found
        for root, _dirs, files in os.walk(lib_root):
            for f in files:
                if f == NATIVE_PAIRIP_LIB:
                    found.append(os.path.join(root, f))
        return found

    def patch(self) -> int:
        if not is_enabled():
            return 0
        libs = self._find_libs()
        if not libs:
            return 0
        dry = is_dry_run()
        self._log(
            f"[*] [PairIP-Native] EXPERIMENTAL"
            f"{' (DRY-RUN)' if dry else ''}: scanning {len(libs)} "
            f"{NATIVE_PAIRIP_LIB} file(s)"
        )
        patched = 0
        for so in libs:
            try:
                with open(so, "rb") as fh:
                    original = fh.read()
            except OSError as e:
                self._log(f"[!] [PairIP-Native] Read fail {so}: {e}")
                continue
            data = bytearray(original)
            try:
                edits = _patch_lib(data)
            except Exception as e:  # never break the pipeline
                self._log(f"[i] [PairIP-Native] Parse skip {so}: {e}")
                continue
            if not edits:
                self._log(
                    f"[i] [PairIP-Native] {os.path.basename(so)}: no "
                    "confidently-identifiable check export — left untouched"
                )
                continue
            if dry:
                patched += 1
                self._log(
                    f"[i] [PairIP-Native] DRY-RUN: would patch "
                    f"{os.path.basename(so)} ({edits} check(s))"
                )
                continue
            backup = so + ".orig"
            try:
                if not os.path.exists(backup):
                    with open(backup, "wb") as fh:
                        fh.write(original)
                with open(so, "wb") as fh:
                    fh.write(bytes(data))
            except OSError as e:
                self._log(f"[!] [PairIP-Native] Write fail {so}: {e}")
                continue
            patched += 1
            self._log(
                f"[✔] [PairIP-Native] Patched {os.path.basename(so)} "
                f"({edits} check(s)); backup at {os.path.basename(backup)}"
            )
        return patched
