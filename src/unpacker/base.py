"""
Unpacker base types — runtime dex recovery for encrypted packers.

PairIP / Tencent Legu / 360 Jiagu encrypt the real ``classes*.dex`` and
decrypt it at runtime in native code, so no *static* tool can recover the
bytecode. The only reliable route is a runtime memory dump: run the app on
a device/emulator under Frida, capture the decrypted dex from process
memory, then rebuild a clean APK whose ``classes*.dex`` are plaintext.

This module defines the shared vocabulary used by the concrete backends and
the repacker:

  * :class:`DexDump`      — one recovered dex blob plus where it came from.
  * :class:`UnpackResult` — the outcome of an unpack attempt.
  * :class:`UnpackerBackend` — the interface every backend implements.
  * :class:`FridaSession` — the injectable seam that lets the Frida backend
    be unit-tested with no hardware (a fake session yields synthetic dex
    buffers).

The design mirrors the ADB orchestration layer: real device paths are
import-verified and exercised through an injectable session, while the
pure-Python repack/validate logic is fully testable on a PC with no device.
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

logger = logging.getLogger(__name__)


# ============================================================
# DEX HEADER CONSTANTS
# ============================================================
# A standard DEX file starts with "dex\n035\0" (or 036/037/038/039). The
# 8-byte magic is the anchor every memory-scan carver looks for.
DEX_MAGIC_PREFIX = b"dex\n"
DEX_MAGIC_RE = None  # compiled lazily in dex_carve to avoid import cost

# Offsets inside the 0x70-byte DEX header.
DEX_HEADER_SIZE = 0x70
DEX_OFF_CHECKSUM = 0x08
DEX_OFF_SIGNATURE = 0x0C
DEX_OFF_FILE_SIZE = 0x20
DEX_OFF_HEADER_SIZE = 0x24
DEX_OFF_ENDIAN_TAG = 0x28
DEX_ENDIAN_CONSTANT = 0x12345678
DEX_REVERSE_ENDIAN_CONSTANT = 0x78563412


# ============================================================
# DATA CLASSES
# ============================================================
@dataclass
class DexDump:
    """One recovered dex blob and its provenance."""

    data: bytes
    source: str = "memory_scan"  # memory_scan | art_hook
    offset: int = 0  # virtual address / file offset it was carved from
    index: int = 0  # assigned order (0-based) once collected

    @property
    def size(self) -> int:
        return len(self.data)

    @property
    def is_valid(self) -> bool:
        return is_valid_dex(self.data)


@dataclass
class UnpackResult:
    """Outcome of an unpack attempt."""

    success: bool = False
    packer_name: str = ""
    dex_dumps: list[DexDump] = field(default_factory=list)
    repacked_apk: str = ""
    backend: str = ""
    strategy_used: str = ""  # memory_scan | art_hook | ""
    error: str = ""
    evidence: list[str] = field(default_factory=list)
    duration_sec: float = 0.0

    @property
    def dex_count(self) -> int:
        return len(self.dex_dumps)

    def to_dict(self) -> dict:
        return {
            "success": self.success,
            "packer_name": self.packer_name,
            "dex_count": self.dex_count,
            "repacked_apk": self.repacked_apk,
            "backend": self.backend,
            "strategy_used": self.strategy_used,
            "error": self.error,
            "evidence": list(self.evidence),
            "duration_sec": round(self.duration_sec, 2),
        }


# ============================================================
# DEX VALIDATION (pure — shared by backends + repacker + tests)
# ============================================================
def is_valid_dex(data: bytes) -> bool:
    """Return True if ``data`` looks like a structurally valid DEX file."""
    if not data or len(data) < DEX_HEADER_SIZE:
        return False
    if not data.startswith(DEX_MAGIC_PREFIX):
        return False
    # 4th magic byte is a version digit ('0'..'9'), 8th is NUL.
    if not (0x30 <= data[4] <= 0x39):
        return False
    if data[7] != 0x00:
        return False
    header_size = int.from_bytes(
        data[DEX_OFF_HEADER_SIZE:DEX_OFF_HEADER_SIZE + 4], "little"
    )
    if header_size != DEX_HEADER_SIZE:
        return False
    endian = int.from_bytes(
        data[DEX_OFF_ENDIAN_TAG:DEX_OFF_ENDIAN_TAG + 4], "little"
    )
    if endian not in (DEX_ENDIAN_CONSTANT, DEX_REVERSE_ENDIAN_CONSTANT):
        return False
    file_size = int.from_bytes(
        data[DEX_OFF_FILE_SIZE:DEX_OFF_FILE_SIZE + 4], "little"
    )
    # A carved buffer may carry trailing bytes from the next mapping, so the
    # declared file_size must be within the buffer, not necessarily equal.
    return DEX_HEADER_SIZE <= file_size <= len(data)


def dex_declared_size(data: bytes) -> int:
    """Return the DEX header's declared file_size (0 if not a dex)."""
    if not data or len(data) < DEX_OFF_FILE_SIZE + 4:
        return 0
    if not data.startswith(DEX_MAGIC_PREFIX):
        return 0
    return int.from_bytes(
        data[DEX_OFF_FILE_SIZE:DEX_OFF_FILE_SIZE + 4], "little"
    )


# ============================================================
# BACKEND INTERFACE
# ============================================================
class UnpackerBackend(ABC):
    """Interface every concrete unpacker backend implements."""

    name: str = "base"

    @abstractmethod
    def available(self) -> tuple[bool, str]:
        """Return (is_available, reason). Never raises."""

    @abstractmethod
    def dump(
        self,
        package: str | None,
        *,
        log_callback=print,
    ) -> list[DexDump]:
        """Run the app and return recovered dex blobs ([] on failure)."""


# ============================================================
# FRIDA SESSION SEAM (injectable for tests)
# ============================================================
@runtime_checkable
class FridaSession(Protocol):
    """The minimal surface the Frida backend needs from a device session.

    A real implementation wraps ``frida``; tests pass a fake that yields
    synthetic dex buffers, so the collection/validation/repack path is
    exercised with no hardware.
    """

    def open(self, package: str | None, launch: str) -> None:
        """Spawn or attach to the target app and load the agent."""

    def collect(self, timeout_sec: float) -> list[bytes]:
        """Return the raw dex buffers the agent reported."""

    def close(self) -> None:
        """Detach / clean up."""


__all__ = [
    "DEX_MAGIC_PREFIX",
    "DEX_HEADER_SIZE",
    "DEX_OFF_CHECKSUM",
    "DEX_OFF_SIGNATURE",
    "DEX_OFF_FILE_SIZE",
    "DEX_OFF_HEADER_SIZE",
    "DEX_OFF_ENDIAN_TAG",
    "DEX_ENDIAN_CONSTANT",
    "DEX_REVERSE_ENDIAN_CONSTANT",
    "DexDump",
    "UnpackResult",
    "UnpackerBackend",
    "FridaSession",
    "is_valid_dex",
    "dex_declared_size",
]
