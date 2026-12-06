"""Phát hiện xung đột giữa các mode patch (research-backed, Report+Warn).

Two layers:

1. ``detect_conflicts`` — the original, conservative *target-overlap* detector.
   Two modes that both write the same file/symbol *might* clobber each other.
   Kept for backward compatibility (and because manifest/dex co-writes really
   do race through the shared FileContentCache).

2. ``analyze_mode_selection`` — the LP-GUI-researched rule engine. Encodes the
   ordering / mutual-exclusion / memory-conflict rules documented for Lucky
   Patcher's own patch menu (see ``UPDATES.md`` → "Patch-conflict rules"):

     * Alternative IAP methods (Reassembly-Dex vs Proxy-Server) are exclusive.
     * "Re-sign with original signature" vs "Copy signature from another app"
       are mutually exclusive resign identities.
     * License "Auto" vs "Auto (Inverse)" detect opposite conditions.
     * "Fake APK archive" must run LAST — later archive rewrites break it.
     * "Disable signature verification" only helps on the ORIGINAL apk.
     * "Other patches" (special mode) are memory-conflict prone; LP recommends
       pairing them with an Auto mode.

Everything here is **advisory**: the pipeline logs the warnings and keeps
running. A conflict never blocks or aborts a build.
"""
from __future__ import annotations

from dataclasses import dataclass

# --------------------------------------------------------------------------- #
# Layer 1 — target overlap (original behaviour, unchanged)
# --------------------------------------------------------------------------- #
MODE_TARGETS: dict[str, list[str]] = {
    "license": ["LicenseValidator", "LicenseChecker"],
    "license_reverse": ["ServerManagedPolicy"],
    "license_extreme": ["LicenseChecker", "ILicensingService"],
    "ads": ["AndroidManifest.xml"],
    "ads_offline": ["isOnline", "isConnected"],
    "net_offline": ["isOnline", "isConnected", "isNetworkAvailable",
                    "hasInternetConnection"],
    "strip_dangerous_perms": ["AndroidManifest.xml"],
    "disable_crc": ["CRC32", "Adler32", "checksum", "verifyCRC"],
    "ads_other": ["AndroidManifest.xml"],
    "sig_disable": ["verifyPurchase", "checkSignature"],
    "sig_integrity": ["MessageDigest", "Signature"],
    "sig_fake_archive": ["ZipEntry"],
    "sig_killer": ["verifySignature", "MessageDigest"],
    "iap_dex": ["BillingClient", "IInAppBillingService"],
    "iap_proxy": ["IInAppBillingService", "AndroidManifest.xml"],
    "change_perms": ["AndroidManifest.xml"],
    "clone": ["AndroidManifest.xml", "smali"],
    "aidl_proxy": ["IInAppBillingServiceProxy", "AndroidManifest.xml"],
}


def detect_conflicts(modes: list[str]) -> list[tuple[str, str, list[str]]]:
    """
    Trả về list các cặp (mode1, mode2, overlapping_targets).
    Rỗng nếu không có xung đột.
    """
    conflicts: list[tuple[str, str, list[str]]] = []
    for i in range(len(modes)):
        for j in range(i + 1, len(modes)):
            ti = set(MODE_TARGETS.get(modes[i], []))
            tj = set(MODE_TARGETS.get(modes[j], []))
            overlap = ti & tj
            if overlap:
                conflicts.append((modes[i], modes[j], sorted(overlap)))
    return conflicts


# --------------------------------------------------------------------------- #
# Layer 2 — LP-GUI-researched rule engine
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ConflictWarning:
    """One advisory conflict. ``severity`` is ``"hard"`` or ``"soft"``.

    ``kind`` is one of ``mutually_exclusive`` / ``ordering`` / ``memory`` /
    ``overlap``. ``message`` is a ready-to-log English line (consistent with
    the other ``[i] [conflict]`` / ``[i] [limit]`` advisory logs).
    """

    severity: str
    kind: str
    modes: tuple[str, ...]
    message: str


# Canonical (mapped) mode names — matched after MODE_MAP normalisation.
# Each rule is (sorted member set, message). A rule fires when *all* members
# are present in the selection.
_MUTUALLY_EXCLUSIVE: tuple[tuple[frozenset[str], str], ...] = (
    (
        frozenset({"iap_dex", "iap_proxy"}),
        "IAP 'Reassembly Dex' and 'Proxy Server' are alternative methods — "
        "using both can conflict; pick one.",
    ),
    (
        frozenset({"resign_original", "resign_copy_sig"}),
        "'Re-sign with original signature' and 'Copy signature from another "
        "app' are mutually exclusive resign identities — pick one.",
    ),
    (
        frozenset({"license", "license_reverse"}),
        "License 'Auto' and 'Auto (Inverse)' detect opposite conditions — "
        "running both may cancel each other out.",
    ),
)

# Modes that are memory-conflict prone when piled on top of a large selection
# (LP: "Other patches" / special mode → recommend pairing with an Auto mode).
_MEMORY_PRONE: frozenset[str] = frozenset({"ads_other", "license_extreme"})
_MEMORY_THRESHOLD = 3  # fire when total selection size reaches this


def _normalise(modes: list[str]) -> list[str]:
    """Map user-facing mode strings (``iap:dex``) to canonical (``iap_dex``)."""
    try:
        from core import mode_registry

        mode_map = mode_registry.MODE_MAP
    except Exception:  # pragma: no cover - registry always importable
        mode_map = {}
    out: list[str] = []
    for m in modes:
        out.append(mode_map.get(m, m))
    return out


def analyze_mode_selection(modes: list[str]) -> list[ConflictWarning]:
    """Return every advisory conflict in ``modes`` (empty list = all clear).

    Accepts user-facing (``iap:dex``) or canonical (``iap_dex``) names.
    Order is deterministic: hard rules first, then ordering, then memory.
    """
    canon = _normalise(modes)
    present = set(canon)
    warnings: list[ConflictWarning] = []

    # 1) Mutually exclusive pairs (hard).
    for members, message in _MUTUALLY_EXCLUSIVE:
        if members <= present:
            warnings.append(ConflictWarning(
                severity="hard",
                kind="mutually_exclusive",
                modes=tuple(sorted(members)),
                message=message,
            ))

    # 2) Ordering — fake archive must be the final archive rewrite.
    if "sig_fake_archive" in present:
        others = present - {"sig_fake_archive"}
        # Any other mode that rewrites the zip/apk after the fact breaks it.
        archive_rewriters = others & {
            "sig_integrity", "sig_killer", "resign_copy_sig",
            "resign_original", "change_perms", "clone",
        }
        if archive_rewriters:
            warnings.append(ConflictWarning(
                severity="soft",
                kind="ordering",
                modes=("sig_fake_archive", *sorted(archive_rewriters)),
                message="'Fake APK archive' must run last — later archive/"
                        "manifest rewrites can break it. Move it to the end.",
            ))

    # 3) sig_disable only helps the ORIGINAL apk.
    if "sig_disable" in present:
        rebuild = (present - {"sig_disable"}) & {
            "license", "license_reverse", "license_extreme", "ads",
            "ads_break", "ads_offline", "ads_other", "ads_full_offline",
            "iap_dex", "iap_proxy", "sig_integrity",
        }
        if rebuild:
            warnings.append(ConflictWarning(
                severity="soft",
                kind="ordering",
                modes=("sig_disable", *sorted(rebuild)),
                message="'Disable signature verification' only works on the "
                        "original APK; combined with rebuild patches it may "
                        "do nothing or harm.",
            ))

    # 4) Memory-conflict prone "other" patches on a large selection.
    if present & _MEMORY_PRONE and len(present) >= _MEMORY_THRESHOLD:
        prone = sorted(present & _MEMORY_PRONE)
        warnings.append(ConflictWarning(
            severity="soft",
            kind="memory",
            modes=tuple(prone),
            message="'Other patches' (special mode) can cause memory "
                    "conflicts on a large selection — LP recommends pairing "
                    "them with an Auto mode.",
        ))

    return warnings
