"""Synthetic APK factory (W5).

Generates APKs of controllable size and structure for large-APK tests.
Output is deterministic given a seed.

These are synthetic *test fixtures* only: they are unsigned ZIPs with a
minimal manifest + DEX entries. They are not installable and make no claims
about bypassing signature verification, DRM, attestation, or Play Protect on
real devices or APKs.

Usage:
    from tools.scripts._apk_factory import make_apk
    apk = make_apk(tmp / "big.apk", size_mb=60, dex_count=3, seed=42)
"""
from __future__ import annotations

import os
import random
import zipfile
from pathlib import Path

# Minimal (synthetic, not necessarily valid) DEX header: magic + 108 zero bytes.
_DEX_HEADER = b"dex\n035\0" + b"\x00" * 108  # 112 bytes
_MANIFEST = (
    b"<?xml version='1.0' encoding='utf-8'?>\n"
    b'<manifest package="com.example.synthetic"/>'
)

# Fixed timestamp for all entries so output is byte-deterministic across runs
# (zipfile.writestr otherwise stamps time.time() into each local header).
_FIXED_DATE_TIME = (1980, 1, 1, 0, 0, 0)


def _dex_payload(rng: random.Random, index: int) -> bytes:
    """Return a synthetic DEX entry body (random, deterministic)."""
    body = bytes(rng.randrange(256) for _ in range(256 + 64 * index))
    return _DEX_HEADER + body


def _padding(rng: random.Random, nbytes: int) -> bytes:
    """Return ``nbytes`` of deterministic pseudo-random padding.

    Uses ``random.Random.randbytes`` (fast C implementation in Python 3.11)
    instead of a per-byte ``randrange`` generator so large fixtures are quick
    to produce.
    """
    return rng.randbytes(nbytes)


def _zip_overhead(entries: dict[str, bytes]) -> int:
    """Rough per-entry ZIP overhead (local header + central directory)."""
    overhead = 0
    for name, _ in entries.items():
        overhead += len(name) + 60  # local header + central dir + data desc.
    return overhead + 256  # end-of-central directory


def make_apk(
    path: str | os.PathLike[str],
    *,
    size_mb: float | None = None,
    dex_count: int = 1,
    files: dict[str, bytes] | None = None,
    seed: int | None = None,
) -> str:
    """Build a synthetic APK (ZIP) at ``path``.

    Always includes ``AndroidManifest.xml`` and ``classes{1..N}.dex``. If
    ``size_mb`` is given, pads with a deterministic dummy entry so the
    on-disk APK is approximately (at least) ``size_mb`` MiB.

    Returns the (string) path to the written APK.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    rng = random.Random(seed if seed is not None else 0)

    entries: dict[str, bytes] = {"AndroidManifest.xml": _MANIFEST}
    for i in range(1, max(dex_count, 1) + 1):
        name = "classes.dex" if i == 1 else f"classes{i}.dex"
        entries[name] = _dex_payload(rng, i)

    if files:
        entries.update(dict(files))

    if size_mb is not None:
        target_bytes = int(size_mb * 1024 * 1024)
        # Estimate current size; add padding to reach the target.
        est = sum(len(d) for d in entries.values()) + _zip_overhead(entries)
        pad = max(target_bytes - est, 0)
        if pad > 0:
            entries["pad.bin"] = _padding(rng, pad)

    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        for name, data in entries.items():
            info = zipfile.ZipInfo(name, date_time=_FIXED_DATE_TIME)
            z.writestr(info, data)

    # One correction pass: if we undershot (overhead estimate low), add more
    # padding and rewrite so the file is at least the requested size.
    if size_mb is not None:
        actual = path.stat().st_size
        target_bytes = int(size_mb * 1024 * 1024)
        if actual < target_bytes:
            extra = _padding(rng, target_bytes - actual + 4096)
            with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
                for name, data in entries.items():
                    info = zipfile.ZipInfo(name, date_time=_FIXED_DATE_TIME)
                    z.writestr(info, data)
                info = zipfile.ZipInfo("pad2.bin", date_time=_FIXED_DATE_TIME)
                z.writestr(info, extra)

    return str(path)


def make_large_apk(path: str | os.PathLike[str], size_mb: float, seed: int = 7) -> str:
    """Convenience: make a large synthetic APK of ``size_mb`` MiB."""
    return make_apk(path, size_mb=size_mb, dex_count=2, seed=seed)
