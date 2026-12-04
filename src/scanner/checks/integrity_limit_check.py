"""
Server-side / native integrity-limit detection — report, don't block.

Some protections *cannot* be satisfied by client-side patching: the verdict is
computed on a remote server (Play Integrity, server-side receipt verification,
server-managed license) or inside a native VM (PairIP's ``libpairipcore.so``).
Left undetected, the app fails at launch/after purchase with no explanation.

This check surfaces those limits as **non-blocking caution** findings
(``color "orange"``, ``action None``): the pipeline still runs every selected
patch — the user is simply warned up-front which checks will remain
authoritative. Detection is class-name / file based (fast, reuses the shared
:class:`~scanner.dex_index.DexIndex`) and never raises.
"""
from __future__ import annotations

import logging
import zipfile

logger = logging.getLogger(__name__)

# Play Integrity API class-name needles (case-insensitive substrings).
_PLAY_INTEGRITY_NEEDLES = (
    "play/core/integrity",
    "integritymanager",
    "standardintegritymanager",
    "integritytokenrequest",
    "integrityverifier",
)

# A server-side receipt / entitlement verifier class: name contains "server"
# plus one of these tokens (heuristic, conservative to avoid false positives).
_SERVER_CLASS_TOKENS = ("receipt", "purchase", "entitlement", "subscription")

_NATIVE_PAIRIP_LIB = "libpairipcore.so"


def _has_finding(findings: list[dict], ftype: str) -> bool:
    return any(f.get("type") == ftype for f in findings)


def _has_pairip_finding(findings: list[dict]) -> bool:
    """True when a PairIP finding was already emitted (avoid duplicates)."""
    return any(
        "pairip" in str(f.get("title", "")).lower()
        or f.get("type") == "license_packed"
        for f in findings
    )


def _add(
    findings: list[dict],
    ftype: str,
    title: str,
    description: str,
    details: list[str],
) -> str | None:
    """Append the caution finding; return its description (or None if dup)."""
    if _has_finding(findings, ftype):
        return None
    findings.append({
        "type": ftype,
        "color": "orange",
        "title": title,
        "description": description,
        "details": details,
        "action": None,
    })
    return description


def _apk_has_native_pairip(apk_path: str) -> bool:
    try:
        with zipfile.ZipFile(apk_path, "r") as z:
            for name in z.namelist():
                if name.endswith(_NATIVE_PAIRIP_LIB):
                    return True
    except Exception as e:  # defensive: never break analysis
        logger.debug("native PairIP probe failed: %s", e)
    return False


def check_integrity_limit(
    apk,
    apk_path,
    get_all_dex_bytes,
    findings: list[dict],
    available_patches: list[str],
    index=None,
) -> list[str]:
    """Append non-blocking caution findings for unpatchable (server/native) checks.

    Returns a list of human-readable limitation strings for the ones newly
    added (empty when nothing new). The pipeline surfaces these as a
    Report+Warn — they never gate or block patching.
    """
    limitations: list[str] = []
    if index is not None:
        # 1) Play Integrity — server-side verdict.
        hit = index.class_containing_any(_PLAY_INTEGRITY_NEEDLES)
        if hit:
            msg = _add(
                findings, "limit_play_integrity",
                "Server-Side Integrity (Play Integrity)",
                f"Play Integrity API detected ({hit}). The verdict is "
                "computed on Google's servers — client-side patches "
                "cannot satisfy it.",
                [hit],
            )
            if msg:
                limitations.append(msg)

        # 2) Server-managed license (LVL ServerManagedPolicy) — server-backed.
        smp = index.class_containing("servermanagedpolicy")
        if smp:
            msg = _add(
                findings, "limit_server_license",
                "Server-Managed License",
                f"LVL ServerManagedPolicy present ({smp}). The final "
                "license verdict is server-backed; client patches force "
                "only the local allow-path.",
                [smp],
            )
            if msg:
                limitations.append(msg)

        # 3) Server receipt / entitlement verifier — possible SSV.
        server_hit = None
        for cname in index.classes:
            cl = cname.lower()
            if "server" in cl and any(t in cl for t in _SERVER_CLASS_TOKENS):
                server_hit = cname
                break
        if server_hit:
            msg = _add(
                findings, "limit_server_receipt",
                "Possible Server-Side Verification",
                f"Server-side receipt/entitlement verifier present "
                f"({server_hit}). Server-side verification (SSV) will "
                "reject client-only purchase emulation.",
                [server_hit],
            )
            if msg:
                limitations.append(msg)

    # 4) Native PairIP VM — static tier is partial (skip if already flagged).
    if not _has_pairip_finding(findings) and _apk_has_native_pairip(apk_path):
        msg = _add(
            findings, "limit_native_pairip",
            "Native PairIP VM (static tier partial)",
            f"{_NATIVE_PAIRIP_LIB} present. The native PairIP VM + "
            "SignatureCheck are out of scope for static smali; the "
            "pairip:bypass mode covers the Java/manifest tier only.",
            [_NATIVE_PAIRIP_LIB],
        )
        if msg:
            limitations.append(msg)

    return limitations
