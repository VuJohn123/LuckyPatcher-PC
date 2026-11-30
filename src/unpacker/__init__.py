"""
Unpacker — runtime dex recovery for encrypted Android packers.

PairIP / Tencent Legu / 360 Jiagu encrypt the real ``classes*.dex`` and
decrypt it at runtime in native code. Static patches match 0 files and fail
silently. The fusion layer already flags this as
``BypassStrategy.UNPACK_REQUIRED``; this package provides the actual escape
hatch: a real runtime memory dumper that produces a clean, repacked APK.

Public entry point:

    from unpacker import unpack_apk, UnpackConfig

    result = unpack_apk(apk_path, package="com.example", config=cfg)
    if result.success:
        apk_path = result.repacked_apk   # now plaintext, patch normally

Honest degradation: with no device / no frida / empty dump, ``result.success``
is False with a human-readable ``error`` — the caller keeps the original APK
and surfaces the UNPACK_REQUIRED guidance. No success is ever faked.

The heavy lifting is split so it is testable with no hardware:
  * :mod:`unpacker.dex_carve` — pure carving/validation/dedup.
  * :mod:`unpacker.repack`    — pure zip repack.
  * :mod:`unpacker.frida_backend` — device path behind an injectable session.
"""
from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass

from unpacker.base import (
    DexDump,
    FridaSession,
    UnpackerBackend,
    UnpackResult,
    is_valid_dex,
)
from unpacker.dex_carve import carve_dex_from_buffer, collect_dumps
from unpacker.frida_backend import FridaDeviceSession, FridaUnpacker
from unpacker.repack import repack_apk

logger = logging.getLogger(__name__)


# ============================================================
# CONFIG
# ============================================================
@dataclass
class UnpackConfig:
    """Runtime-tunable options for :func:`unpack_apk`."""

    enabled: bool = True
    backend: str = "auto"  # auto | frida
    device: str = "auto"  # serial or "auto"
    launch: str = "spawn"  # spawn | attach
    package: str | None = None  # required for attach; optional for spawn
    scan_stride: int = 4
    max_dump_mb: int = 256
    collect_timeout: float = 30.0

    @classmethod
    def from_config_dict(cls, cfg: dict | None) -> UnpackConfig:
        """Build from the ``unpacker:`` section of the app config."""
        cfg = cfg or {}
        return cls(
            enabled=bool(cfg.get("enabled", True)),
            backend=str(cfg.get("backend", "auto")),
            device=str(cfg.get("device", "auto")),
            launch=str(cfg.get("launch", "spawn")),
            package=cfg.get("package") or None,
            scan_stride=int(cfg.get("scan_stride", 4)),
            max_dump_mb=int(cfg.get("max_dump_mb", 256)),
            collect_timeout=float(cfg.get("collect_timeout", 30.0)),
        )


# ============================================================
# BACKEND SELECTION
# ============================================================
def _select_backend(config: UnpackConfig, log_callback):
    """Return an available backend, or (None, reason)."""
    if config.backend not in ("auto", "frida"):
        return None, f"unknown backend: {config.backend}"

    device = None if config.device == "auto" else config.device
    backend = FridaUnpacker(
        device_serial=device,
        launch=config.launch,
        collect_timeout=config.collect_timeout,
        log_callback=log_callback,
    )
    ok, reason = backend.available()
    if ok:
        return backend, reason
    return None, reason


# ============================================================
# ORCHESTRATOR
# ============================================================
def unpack_apk(
    apk_path: str,
    *,
    package: str | None = None,
    config: UnpackConfig | None = None,
    output_apk: str | None = None,
    backend: UnpackerBackend | None = None,
    log_callback=print,
) -> UnpackResult:
    """Detect → dump → validate → repack an encrypted APK.

    Args:
        apk_path: the packed APK to recover.
        package: target package name (needed to spawn/attach).
        config: :class:`UnpackConfig` (defaults to an enabled auto config).
        output_apk: where to write the repacked APK (default: alongside input
            with ``.unpacked.apk`` suffix).
        backend: inject a backend (tests); when given, availability is assumed.
        log_callback: progress sink.

    Returns:
        :class:`UnpackResult` — ``success`` is True only when a valid repacked
        APK was produced. Never raises for expected failure modes.
    """
    t0 = time.monotonic()
    config = config or UnpackConfig()
    pkg = package or config.package
    result = UnpackResult()

    if not config.enabled:
        result.error = "unpacker disabled"
        return result

    if not os.path.exists(apk_path):
        result.error = f"APK not found: {apk_path}"
        return result

    # Resolve output path.
    if output_apk is None:
        root, _ = os.path.splitext(apk_path)
        output_apk = f"{root}.unpacked.apk"

    # Resolve backend.
    if backend is None:
        backend, reason = _select_backend(config, log_callback)
        if backend is None:
            result.error = reason
            log_callback(f"[i] [Unpack] skipped: {reason}")
            result.duration_sec = time.monotonic() - t0
            return result
    result.backend = getattr(backend, "name", "unknown")

    # Dump.
    log_callback(
        f"[*] [Unpack] dumping dex from {pkg or '<no package>'} "
        f"via {result.backend}..."
    )
    try:
        dumps = backend.dump(pkg, log_callback=log_callback)
    except Exception as e:
        result.error = f"dump failed: {e}"
        logger.warning("Unpack dump failed: %s", e)
        result.duration_sec = time.monotonic() - t0
        return result

    valid = [d for d in dumps if is_valid_dex(d.data)]
    result.dex_dumps = valid
    if not valid:
        result.error = "no valid dex recovered (app not running or protected)"
        log_callback(f"[!] [Unpack] {result.error}")
        result.duration_sec = time.monotonic() - t0
        return result

    result.strategy_used = valid[0].source
    result.evidence.append(f"dex_count={len(valid)}")

    # Repack.
    log_callback(
        f"[*] [Unpack] repacking {len(valid)} dex → {output_apk}"
    )
    try:
        repack_apk(apk_path, valid, output_apk, log_callback=log_callback)
    except Exception as e:
        result.error = f"repack failed: {e}"
        logger.warning("Unpack repack failed: %s", e)
        result.duration_sec = time.monotonic() - t0
        return result

    result.success = True
    result.repacked_apk = output_apk
    result.duration_sec = time.monotonic() - t0
    log_callback(
        f"[✔] [Unpack] success: {len(valid)} dex recovered in "
        f"{result.duration_sec:.1f}s → {output_apk}"
    )
    return result


__all__ = [
    "UnpackConfig",
    "unpack_apk",
    "UnpackResult",
    "UnpackerBackend",
    "DexDump",
    "FridaSession",
    "FridaUnpacker",
    "FridaDeviceSession",
    "repack_apk",
    "carve_dex_from_buffer",
    "collect_dumps",
    "is_valid_dex",
]
