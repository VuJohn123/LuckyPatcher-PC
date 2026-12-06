"""
Client-side CRC / checksum self-check disabler.

Neutralises the *boolean* integrity self-check methods that apps use to detect a
modified APK (zip/dex CRC, checksum, hash compare) so they always report "valid":

  - ``verifyCRC`` / ``checkCRC`` / ``validateCRC`` / ``isCRCValid``
  - ``verifyChecksum`` / ``checkChecksum`` / ``validateChecksum``
  - ``verifyZipIntegrity`` / ``checkZipIntegrity``
  - ``verifyDexIntegrity`` / ``validateIntegrity``

Only methods returning ``boolean`` (``)Z``) are rewritten (forced ``true``), so a
CRC *compute* helper that returns ``int`` is never corrupted. This is narrower
and more precise than the broad ``sig_integrity`` mode (which also covers
hash/tamper/root/frida). Conservative & idempotent (see ``smali_transforms``):
abstract/native and annotated methods are skipped; a second run patches 0 files.

Honest scope: client-side CRC/checksum checks only. This does **not** defeat
server-side integrity, signature verification (use ``sig_disable`` /
``sig_integrity``) or hardware attestation.
"""
from __future__ import annotations

import logging

from patcher.base import BasePatcher
from patcher.smali_transforms import neutralize_typed

logger = logging.getLogger(__name__)

_CRC_CHECK_METHODS: tuple[str, ...] = (
    "verifyCRC",
    "checkCRC",
    "validateCRC",
    "isCRCValid",
    "verifyChecksum",
    "checkChecksum",
    "validateChecksum",
    "isChecksumValid",
    "verifyZipIntegrity",
    "checkZipIntegrity",
    "verifyDexIntegrity",
    "checkDexIntegrity",
    "validateIntegrity",
    "verifyIntegrity",
)

# (class-hint, method, return-type filter, early-return kind)
# ret "Z" restricts to boolean overloads; kind "true" -> return true.
_TARGETS: tuple[tuple[str | None, str, str | None, str], ...] = tuple(
    (None, name, "Z", "true") for name in _CRC_CHECK_METHODS
)

_KEYWORDS = tuple(dict.fromkeys(
    ["CRC32", "Adler32", "checksum", "Checksum", "verifyCRC"]
    + list(_CRC_CHECK_METHODS)
))


class CRCDisablePatcher(BasePatcher):
    """Force boolean CRC / checksum self-checks to report valid (idempotent)."""

    def patch(self) -> int:
        self._log_traced(
            "[*] [CRCDisable] Forcing boolean CRC/checksum checks true "
            f"({len(_CRC_CHECK_METHODS)} method names)"
        )

        def _transform(content: str, filepath: str) -> str | None:
            norm = filepath.replace("\\", "/")
            new_content, n = neutralize_typed(content, _TARGETS, norm)
            return new_content if n else None

        return self.patch_files(
            _transform,
            prefilter_keywords=_KEYWORDS,
            label="CRCDisable",
        )
