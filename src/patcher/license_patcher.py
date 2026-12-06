"""
License verification patcher — Auto + Reverse Auto.

v4 (2026):
  - Mở rộng patterns: Google LVL, Google Play Billing (v3-v7 license),
    Amazon DRM, Samsung IAP license, custom license managers.
  - Method name heuristics + content-based detection.
  - path_hints prefilter (giảm 52845 → ~500 files).
"""
from __future__ import annotations

import logging
import re

from core.smali_utils import REGEX_BOOLEAN_METHOD
from patcher.base import BasePatcher
from patcher.smali_transforms import neutralize_typed

logger = logging.getLogger(__name__)


# ============================================================
# METHOD NAME PATTERNS (case-insensitive matching)
# ============================================================
LICENSE_KEYWORDS = frozenset({
    # Google LVL
    "allow", "dontallow",
    "checklicense", "islicensed", "verifylicense",
    "licensevalid", "hasvalidlicense",
    "onlicensecheck", "onlicensefail", "onlicenseerror",
    "validateLicense".lower(), "checkLicenseInternal".lower(),
    # Google Play Billing (v3+ license as purchase)
    "ispurchased", "haspurchased", "ispurchasevalid",
    "verifypurchase", "validatepurchase",
    "checkpurchase", "verifyreceipt",
    # Pro / Premium flags
    "ispro", "isproversion", "ispremiumuser", "ispaiduser",
    "isfullversion", "isunlocked", "ispremium",
    "haspro", "hassubscription", "issubscribed",
    "checkprostatus", "verifyprostatus", "checkpremium",
    # Custom wrappers
    "islicensedapp", "islicensevalid", "isapplicensed",
    "verifyapplicense", "checkapplicense",
    # Amazon DRM
    "isamazonlicensed", "checkamazonlicense",
    # Samsung
    "issamsunglicensed",
    # Huawei
    "ishuaweilicensed",
    "checkhuaweilicense",
    # Microsoft Store
    "isstorelicensed", "checkstorelicense",
})

# Content-level signals — 1 hit đủ để coi file có license logic
_CONTENT_SIGNALS = (
    "LicenseChecker",
    "LicenseCheckerCallback",
    "ILicensingService",
    "LicenseValidator",
    "ServerManagedPolicy",
    "com.google.android.vending.licensing",
    "com.amazon.venezia",
    "com.sec.android.iap",
    "com.huawei.hms.iap",
    "com.microsoft.deviceLicensing",
    "isProUser", "isPremiumUser",
)

# Broad keyword prefilter — used in patch_files(prefilter_keywords=...)
_PREFILTER_KEYWORDS = (
    "LicenseChecker", "LicenseCheckerCallback", "ServerManagedPolicy",
    "LicenseValidator", "ILicensingService",
    "isProUser", "isPremiumUser", "isLicensed",
    "com.amazon.venezia", "com.sec.android.iap",
)

_BLACKLIST = (
    "offlinelicensehelper",
    "licensinglistener",   # often analytics listener
    "bidtoken",
)

_PATH_HINTS = (
    "license", "licensing", "lvl", "validator", "vending",
    "purchase", "billing", "iap", "premium",
    "amazon", "samsung", "store",
)

# "pro" không dùng như substring: "proxy"/"provider"/"product" chiếm ~5k file
# và gần như không bao giờ là license. Chỉ match token "pro" hoặc CamelCase
# "ProX" (ProManager, ProUser) — tránh bỏ sót class Pro thật.
_PATH_PATTERNS = (
    r"(?<![A-Za-z0-9])[Pp]ro(?![A-Za-z0-9])",
    r"Pro[A-Z0-9]",
)

# Class-hinted validator targets — the LVL/authorization path that the keyword
# engine can miss on obfuscated apps. Scoped to the known licensing packages so
# generic names ("verify", "check") never cross-patch unrelated code.
#   (class-hint, method, return-type filter, early-return kind)
_LICENSE_CLASS_TARGETS: tuple[
    tuple[str | None, str, str | None, str], ...
] = (
    # Google LVL — com.google.android.vending.licensing.*
    ("com/google/android/vending/licensing", "allowAccess", "Z", "true"),
    ("com/google/android/vending/licensing", "verify", "Z", "true"),
    ("com/google/android/vending/licensing", "checkAccess", "V", "void"),
    ("com/google/android/vending/licensing", "processServerResponse", "V",
     "void"),
    # Amazon DRM — com.amazon.venezia.*
    ("com/amazon/venezia", "verify", "Z", "true"),
    # Samsung IAP / license — com.sec.android.iap / samsung licensing
    ("com/sec/android/iap", "verify", "Z", "true"),
    ("com/samsung/android/iap", "verify", "Z", "true"),
    # Huawei IAP / license — com.huawei.hwid / com.huawei.hms
    ("com/huawei/hwid", "verify", "Z", "true"),
    ("com/huawei/hms/iap", "verify", "Z", "true"),
    # Microsoft Store license (com.microsoft.store / com.microsoft.deviceLicensing)
    ("com/microsoft/store", "verify", "Z", "true"),
    ("com/microsoft/devicelicensing", "verify", "Z", "true"),
)


class LicensePatcher(BasePatcher):
    def patch(self) -> int:
        return self.patch_license_check() + self.patch_known_classes()

    def patch_license_check(self) -> int:
        """Auto mode — patch known license boolean methods."""
        self.log("[*] [LicensePatcher] Auto mode")

        def _transform(content: str, filepath: str) -> str | None:
            fp_lower = filepath.replace("\\", "/").lower()
            if any(bl in fp_lower for bl in _BLACKLIST):
                return None

            # Quick filter: chỉ xử lý file có license signal
            has_signal = any(
                s in content for s in _CONTENT_SIGNALS
            )
            # Fallback: match method name in small files
            if not has_signal and not any(
                kw in content.lower() for kw in LICENSE_KEYWORDS
            ):
                return None

            modified = False
            for match in REGEX_BOOLEAN_METHOD.finditer(content):
                full = match.group(0)
                name = match.group(1).split("(")[0].lower()
                if name not in LICENSE_KEYWORDS:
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
                modified = True

            return content if modified else None

        return self.patch_files(
            _transform,
            prefilter_keywords=_PREFILTER_KEYWORDS,
            path_hints=_PATH_HINTS,
            path_patterns=_PATH_PATTERNS,
            label="LicensePatcher",
        )

    # ============================================================
    # KNOWN-CLASS VALIDATOR PASS (obfuscation-resistant)
    # ============================================================
    def patch_known_classes(self) -> int:
        """Patch the LVL / Amazon authorization path by class + signature.

        Complements the keyword engine: targets the exact validator methods
        (``allowAccess`` / ``verify`` / ``checkAccess`` ...) inside the known
        licensing packages, so it survives method-name obfuscation and never
        touches unrelated ``verify``/``check`` methods elsewhere.
        """
        self.log("[*] [LicensePatcher] Known-class validator pass")

        def _transform(content: str, filepath: str) -> str | None:
            norm = filepath.replace("\\", "/")
            new_content, changed = neutralize_typed(
                content, _LICENSE_CLASS_TARGETS, norm
            )
            return new_content if changed else None

        return self.patch_files(
            _transform,
            prefilter_keywords=(
                "com/google/android/vending/licensing",
                "com/amazon/venezia",
            ),
            path_hints=("licensing", "vending", "venezia", "amazon"),
            label="LicensePatcher-Class",
        )

    # ============================================================
    # REVERSE AUTO — ServerManagedPolicy constructor stub
    # ============================================================
    def patch_reverse_auto(self) -> int:
        self.log("[*] [LicensePatcher] Reverse Auto mode")

        def _transform(content: str, filepath: str) -> str | None:
            if "ServerManagedPolicy" not in content:
                return None

            pat = re.compile(
                r"(\.method\s+(?:public|protected)\s+constructor\s+"
                r"<init>\([^)]*\)V\s+"
                r"\.registers\s+\d+\s*)"
                r".*?"
                r"(\.end\s+method)",
                re.DOTALL,
            )
            m = pat.search(content)
            if not m:
                return None

            header_block = m.group(1)
            lines = header_block.split("\n")
            method_header = lines[0]
            registers = next(
                (line.strip() for line in lines if ".registers" in line),
                "    .registers 1",
            )
            replacement = (
                f"{method_header}\n"
                f"    {registers}\n"
                "    return-void\n"
                ".end method"
            )
            return content[: m.start()] + replacement + content[m.end():]

        return self.patch_files(
            _transform,
            prefilter_keywords=("ServerManagedPolicy",),
            path_hints=_PATH_HINTS,
            path_patterns=_PATH_PATTERNS,
            label="LicensePatcher-Rev",
        )
