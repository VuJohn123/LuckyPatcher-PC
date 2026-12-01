"""
Signature verification killer patcher — LP 12.10.8 (by SteweEliteModder).

A distinct, leaner signature-bypass method that neutralizes an app's own
signature / integrity self-check at the smali level:

  - boolean verify / check / integrity methods → return true
  - PackageManager.checkSignatures / PackageManagerServiceUtils.compareSignatures
    call-sites → 0 (MATCH)
  - MessageDigest.isEqual (V2/V3 digest compare) → force equal

Complements ``signature_patcher`` (disable-verify) and
``signature_integrity_patcher`` with a targeted transform. Regexes are fixed
and internal (no ReDoS surface).
"""
from __future__ import annotations

import logging
import re

from core.smali_utils import REGEX_SIGNATURE_METHOD
from patcher.base import BasePatcher

logger = logging.getLogger(__name__)


_CONST4_SAFE_REG_RE = re.compile(r"v(?:[0-9]|1[0-5])$")


def _bool_const(reg: str, value: int) -> str:
    """Emit the narrowest valid const form for a 0/1 boolean result."""
    if _CONST4_SAFE_REG_RE.fullmatch(reg):
        return f"const/4 {reg}, 0x{value:x}"
    return f"const/16 {reg}, 0x{value:x}"


_KILLER_KEYWORDS = (
    "verifyPurchase", "checkSignature", "validatePurchase",
    "Signature", "checkSignatures", "getSignatures",
    "compareSignatures", "isSignatureValid", "verifySignature",
    "getSignature", "checkCertificate", "verifyCertificate",
    "certificateMatch", "IntegrityCheck", "attestation",
    "isDebug", "isDebuggable", "isEmulator", "isRooted", "checkRoot",
    "MessageDigest", "isEqual",
)

_PATH_HINTS = (
    "signature", "sign", "integrity", "security", "checksum",
    "verify", "hash", "cert", "attestation", "safetynet",
    "playintegrity", "tamper", "license",
)

_CHECK_SIG_CALL_RE = re.compile(
    r"(invoke-virtual\s+\{[^}]*\},\s+"
    r"Landroid/content/pm/PackageManager;->checkSignatures\([^)]*\)I\s*\n"
    r"\s+move-result(?:-object)?\s+(v\d+|p\d+))",
    re.MULTILINE,
)

_COMPARE_SIG_CALL_RE = re.compile(
    r"(invoke-static\s+\{[^}]*\},\s+"
    r"Landroid/content/pm/PackageManagerServiceUtils;->compareSignatures"
    r"\([^)]*\)I\s*\n"
    r"\s+move-result(?:-object)?\s+(v\d+|p\d+))",
    re.MULTILINE,
)

_DIGEST_EQUAL_RE = re.compile(
    r"(invoke-static\s+\{[^}]*\},\s+"
    r"Ljava/security/MessageDigest;->isEqual\([^)]*\)Z\s*\n"
    r"\s+move-result\s+(v\d+|p\d+))",
    re.MULTILINE,
)


class SignatureKillerPatcher(BasePatcher):
    """LP 12.10.8 'Signature verification killer' (SteweEliteModder)."""

    def patch(self) -> int:
        self.log("[*] [SignatureKiller] LP 12.10.8 (SteweEliteModder)")

        def _transform(content: str, filepath: str) -> str | None:
            original = content
            content = self._patch_method_bodies(content)
            content = self._patch_sig_calls(content)
            content = self._patch_digest_equal(content)
            return content if content != original else None

        return self.patch_files(
            _transform,
            prefilter_keywords=_KILLER_KEYWORDS,
            path_hints=_PATH_HINTS,
            label="SignatureKiller",
        )

    def _patch_method_bodies(self, content: str) -> str:
        for match in REGEX_SIGNATURE_METHOD.finditer(content):
            full = match.group(0)
            name = match.group(1).lower()
            if not any(k.lower() in name for k in _KILLER_KEYWORDS):
                continue
            if ".annotation" in full:
                continue
            header = full.split("\n")[0]
            replacement = (
                f"{header}\n"
                "    .locals 1\n"
                "    const/4 v0, 0x1\n"
                "    return v0\n"
                ".end method"
            )
            content = content.replace(full, replacement)
        return content

    def _patch_sig_calls(self, content: str) -> str:
        def _replace(m: re.Match) -> str:
            invoke = m.group(1).split("\n")[0]
            return f"{invoke}\n    {_bool_const(m.group(2), 0x0)}"

        content = _CHECK_SIG_CALL_RE.sub(_replace, content)
        return _COMPARE_SIG_CALL_RE.sub(_replace, content)

    def _patch_digest_equal(self, content: str) -> str:
        def _replace(m: re.Match) -> str:
            invoke = m.group(1).split("\n")[0]
            return f"{invoke}\n    {_bool_const(m.group(2), 0x1)}"

        return _DIGEST_EQUAL_RE.sub(_replace, content)
