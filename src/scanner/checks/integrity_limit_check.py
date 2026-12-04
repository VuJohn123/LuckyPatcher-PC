"""
Server-side / native integrity-limit detection — report, don't block.

Some protections *cannot* be satisfied by client-side patching: the verdict is
computed on a remote server (Play Integrity, server-side receipt verification,
server-managed license, Play Protect / SafetyNet attestation) or inside a native
VM (PairIP's ``libpairipcore.so``). Left undetected, the app fails at
launch/after purchase with no explanation.

This check surfaces those limits as **non-blocking caution** findings
(``color "orange"``, ``action None``): the pipeline still runs every selected
patch — the user is simply warned up-front which checks will remain
authoritative. Detection is class-name / file based (fast, reuses the shared
:class:`~scanner.dex_index.DexIndex`) and never raises.

Each finding carries a ``severity``:

  * ``"hard"`` — authoritative server/native verdict; client patching cannot
    change the outcome (Play Integrity, SafetyNet/Play Protect, server license,
    native PairIP VM).
  * ``"soft"`` — heuristic / possibly-bypassable (server receipt verifier,
    in-app-update gating, asset-pack delivery).

When several limit families co-occur (the 2026 defense-in-depth case common in
banking / games) a single aggregated ``limit_defense_in_depth`` caution is
appended so the UI can show one clear "stacked defenses" warning.

:func:`limitations_to_json` renders the limit findings as a JSON string for CI /
telemetry / the CLI ``--json`` path.
"""
from __future__ import annotations

import json
import logging
import zipfile

logger = logging.getLogger(__name__)

# ---- Needle groups (case-insensitive class-name substrings) ----
# Play Integrity API (classic + Standard).
_PLAY_INTEGRITY_NEEDLES = (
    "play/core/integrity",
    "integritymanager",
    "standardintegritymanager",
    "integritytokenrequest",
    "integritytokenresponse",
    "integrityverifier",
    "standardintegrity",
)

# Google Play in-app update gating (client can sometimes defer, so soft).
_PLAY_UPDATE_NEEDLES = (
    "play/core/appupdate",
    "appupdatemanager",
    "appupdateinfo",
    "installstateupdated",
)

# Play Protect / SafetyNet attestation (server-verified → hard).
_SAFETYNET_NEEDLES = (
    "safetynet",
    "safetynetclient",
    "playprotect",
    "verifyapps",
)

# Asset-pack delivery gating (soft; usually an integrity side-channel).
_ASSET_DELIVERY_NEEDLES = (
    "play/core/assetdelivery",
    "assetpackmanager",
    "assetpackstate",
)

# A server-side receipt / entitlement verifier class: name contains "server"
# plus one of these tokens (heuristic, conservative to avoid false positives).
_SERVER_CLASS_TOKENS = ("receipt", "purchase", "entitlement", "subscription")

_NATIVE_PAIRIP_LIB = "libpairipcore.so"

# Families that count toward the defense-in-depth aggregation.
_DEFENSE_IN_DEPTH_TYPES = (
    "limit_play_integrity",
    "limit_safetynet",
    "limit_server_license",
    "limit_server_receipt",
    "limit_native_pairip",
)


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
    severity: str = "hard",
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
        "severity": severity,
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


def limitations_to_json(findings: list[dict]) -> str:
    """Render the ``limit_*`` findings as a compact JSON string (CI/telemetry)."""
    payload = [
        {
            "type": f.get("type"),
            "title": f.get("title"),
            "description": f.get("description"),
            "severity": f.get("severity", "hard"),
            "details": f.get("details", []),
        }
        for f in findings
        if str(f.get("type", "")).startswith("limit_")
    ]
    return json.dumps(payload, ensure_ascii=False)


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

    def _record(msg: str | None) -> None:
        if msg:
            limitations.append(msg)

    if index is not None:
        # 1) Play Integrity — server-side verdict (hard).
        hit = index.class_containing_any(_PLAY_INTEGRITY_NEEDLES)
        if hit:
            _record(_add(
                findings, "limit_play_integrity",
                "Server-Side Integrity (Play Integrity)",
                f"Play Integrity API detected ({hit}). The verdict is "
                "computed on Google's servers — client-side patches "
                "cannot satisfy it.",
                [hit], "hard",
            ))

        # 2) Play Protect / SafetyNet attestation — server-verified (hard).
        sn = index.class_containing_any(_SAFETYNET_NEEDLES)
        if sn:
            _record(_add(
                findings, "limit_safetynet",
                "Play Protect / SafetyNet Attestation",
                f"Device-attestation API present ({sn}). The attestation "
                "token is verified on Google's servers; a patched client "
                "cannot forge a valid verdict.",
                [sn], "hard",
            ))

        # 3) Server-managed license (LVL ServerManagedPolicy) — server-backed.
        smp = index.class_containing("servermanagedpolicy")
        if smp:
            _record(_add(
                findings, "limit_server_license",
                "Server-Managed License",
                f"LVL ServerManagedPolicy present ({smp}). The final "
                "license verdict is server-backed; client patches force "
                "only the local allow-path.",
                [smp], "hard",
            ))

        # 4) Server receipt / entitlement verifier — possible SSV (soft).
        server_hit = None
        for cname in index.classes:
            cl = cname.lower()
            if "server" in cl and any(t in cl for t in _SERVER_CLASS_TOKENS):
                server_hit = cname
                break
        if server_hit:
            _record(_add(
                findings, "limit_server_receipt",
                "Possible Server-Side Verification",
                f"Server-side receipt/entitlement verifier present "
                f"({server_hit}). Server-side verification (SSV) will "
                "reject client-only purchase emulation.",
                [server_hit], "soft",
            ))

        # 5) Play in-app update gating (soft — client can sometimes defer).
        upd = index.class_containing_any(_PLAY_UPDATE_NEEDLES)
        if upd:
            _record(_add(
                findings, "limit_play_update",
                "In-App Update Gating",
                f"Play in-app update API present ({upd}). The app may "
                "refuse to run on a stale build; the update prompt itself "
                "is a client surface, but the Play-side version policy "
                "remains authoritative.",
                [upd], "soft",
            ))

        # 6) Asset-pack delivery gating (soft — integrity side-channel).
        asset = index.class_containing_any(_ASSET_DELIVERY_NEEDLES)
        if asset:
            _record(_add(
                findings, "limit_asset_delivery",
                "Asset-Pack Delivery Gating",
                f"Play asset-pack delivery present ({asset}). Missing / "
                "mismatched packs can break content loading; delivery is "
                "Play-gated.",
                [asset], "soft",
            ))

    # 7) Native PairIP VM — static tier is partial (skip if already flagged).
    if not _has_pairip_finding(findings) and _apk_has_native_pairip(apk_path):
        _record(_add(
            findings, "limit_native_pairip",
            "Native PairIP VM (static tier partial)",
            f"{_NATIVE_PAIRIP_LIB} present. The native PairIP VM + "
            "SignatureCheck are out of scope for static smali; the "
            "pairip:bypass mode covers the Java/manifest tier only.",
            [_NATIVE_PAIRIP_LIB], "hard",
        ))

    # 8) Defense-in-depth — aggregate when ≥2 limit families co-occur.
    present = [t for t in _DEFENSE_IN_DEPTH_TYPES if _has_finding(findings, t)]
    if len(present) >= 2 and not _has_finding(findings, "limit_defense_in_depth"):
        _record(_add(
            findings, "limit_defense_in_depth",
            "Stacked Defenses (defense-in-depth)",
            f"{len(present)} independent server/native checks detected "
            f"({', '.join(present)}). This app layers protections — a "
            "single client patch will not satisfy the stack; expect "
            "residual server-side enforcement.",
            present, "hard",
        ))

    return limitations
