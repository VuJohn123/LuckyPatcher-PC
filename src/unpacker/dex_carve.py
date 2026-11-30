"""
Dex carving — recover valid dex blobs from a raw memory buffer.

The Frida agent scans the target process's memory and streams candidate
regions back to the host. This module turns those raw regions into validated,
deduplicated :class:`~unpacker.base.DexDump` objects.

It is deliberately pure (no ``frida`` import) so the carving, validation,
dedup and truncation logic is fully unit-testable on a PC.

Two entry points:

  * :func:`carve_dex_from_buffer` — scan one contiguous buffer for every
    embedded dex (used when the agent sends whole mappings).
  * :func:`collect_dumps` — validate, truncate to the declared size, dedup
    by content hash, and order a list of candidate buffers.
"""
from __future__ import annotations

import hashlib
import logging

from unpacker.base import (
    DEX_HEADER_SIZE,
    DEX_MAGIC_PREFIX,
    DexDump,
    dex_declared_size,
    is_valid_dex,
)

logger = logging.getLogger(__name__)

# A dex smaller than this is never a real app dex (header alone is 0x70).
_MIN_DEX_BYTES = DEX_HEADER_SIZE

# How far past a candidate's declared end we trust the buffer before
# rejecting it as a false magic match.
_MAX_CARVE_SCAN = 512 * 1024 * 1024  # 512 MB hard cap per buffer


def _truncate_to_declared(data: bytes) -> bytes:
    """Trim a carved buffer to the dex header's declared file_size."""
    declared = dex_declared_size(data)
    if declared and declared <= len(data):
        return data[:declared]
    return data


def carve_dex_from_buffer(buf: bytes, source: str = "memory_scan") -> list[DexDump]:
    """Find every valid dex embedded in ``buf``.

    Scans for the ``dex\\n`` magic, validates each candidate's header, and
    returns one :class:`DexDump` per distinct valid dex found (truncated to
    the declared size).
    """
    if not buf:
        return []

    dumps: list[DexDump] = []
    seen: set[str] = set()
    pos = 0
    scan_limit = min(len(buf), _MAX_CARVE_SCAN)
    magic_len = len(DEX_MAGIC_PREFIX)

    while pos < scan_limit:
        idx = buf.find(DEX_MAGIC_PREFIX, pos)
        if idx < 0:
            break
        # Advance past this magic so overlapping matches still progress.
        pos = idx + magic_len

        candidate = buf[idx:]
        if len(candidate) < _MIN_DEX_BYTES:
            break
        if not is_valid_dex(candidate):
            continue

        candidate = _truncate_to_declared(candidate)
        digest = hashlib.sha1(candidate).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        dumps.append(DexDump(data=candidate, source=source, offset=idx))

    return dumps


def collect_dumps(
    buffers: list[bytes],
    *,
    primary_source: str = "memory_scan",
    fallback_source: str = "art_hook",
) -> list[DexDump]:
    """Validate, truncate, dedup and order candidate dex buffers.

    Each buffer is first treated as a possible whole dex; if it is not a
    valid dex on its own it is carved for embedded dexes. Results are
    deduplicated by content hash and ordered deterministically.
    """
    collected: list[DexDump] = []
    seen: set[str] = set()

    for buf in buffers:
        if not buf:
            continue
        source = primary_source
        if is_valid_dex(buf):
            candidates = [DexDump(data=_truncate_to_declared(buf), source=source)]
        else:
            candidates = carve_dex_from_buffer(buf, source=source)

        for dump in candidates:
            digest = hashlib.sha1(dump.data).hexdigest()
            if digest in seen:
                continue
            seen.add(digest)
            collected.append(dump)

    # Order by on-disk class order: smallest offset first is a decent proxy;
    # fall back to size for hook-sourced dumps without offsets.
    collected.sort(key=lambda d: (d.offset, d.size))
    for i, dump in enumerate(collected):
        dump.index = i
    return collected


__all__ = [
    "carve_dex_from_buffer",
    "collect_dumps",
]
