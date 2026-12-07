"""findings_i18n — localize analyzer findings for the UI.

The scanner layer (``scanner/*``) is the technical layer and emits findings
with English ``title`` / ``description`` (used by logs and tests). The UI is
user-facing, so findings are translated here at display time based on their
``type`` and structured fields (``details`` / ``color`` / ``description``).

Design:
  - ``localize_findings`` returns a new list; the input dicts are never mutated
    (the controller keeps the raw English findings for re-render on language
    switch).
  - Every field access is defensive: any parsing error falls back to the
    original English text for that finding (honest degradation, never a crash).
  - Missing i18n keys fall back through ``t()`` (current → en → key), so a
    partial translation set still renders.
"""
from __future__ import annotations

import re
from threading import Lock

from core.i18n import get_language
from core.i18n import t as _real_t

# Per-(key, lang) memoization of ``t()`` lookups. A detail page can issue
# 2–5 ``t()`` calls per finding across dozens of findings; caching the raw
# translated string (formatting applied after) avoids repeated dict traversals
# and translation-file hits. Keyed by the current language so a runtime
# language switch automatically misses and recomputes.
_T_CACHE: dict[tuple[str, str], str] = {}
_T_LOCK = Lock()


def t(key: str, **fmt) -> str:
    """i18n lookup (shadows ``core.i18n.t``) memoized per (key, lang)."""
    lang = get_language()
    ck = (key, lang)
    with _T_LOCK:
        value = _T_CACHE.get(ck)
    if value is None:
        value = _real_t(key)
        with _T_LOCK:
            _T_CACHE[ck] = value
    if fmt:
        try:
            return value.format(**fmt)
        except (KeyError, ValueError):
            return value
    return value

# "Activities: 3, Services: 1, Receivers: 2, Providers: 0"
_COMPONENT_RE = re.compile(r"(\w+):\s*(\d+)")
_WATERMARK_DATE_RE = re.compile(r"Patched on (.+)$")
_MATCHED_RE = re.compile(r"matched:\s*(.*)\)\s*$")
_PAREN_RE = re.compile(r"\(([^)]*)\)\s*$")
_CLASS_DESC_RE = re.compile(r"^(Class|Activity):\s*(.+)$")
_PAIRIP_RE = re.compile(r"PairIP license check:\s*(.+?)\s*—")


def _as_list(value: object) -> list:
    return value if isinstance(value, list) else []


def _join_details(details: list) -> str:
    return ", ".join(str(d) for d in details)


def _localize_one(finding: dict) -> dict:
    ftype = finding.get("type", "")
    title = finding.get("title", "") or ""
    desc = finding.get("description", "") or ""
    color = finding.get("color")
    details = _as_list(finding.get("details"))

    out = dict(finding)

    # ---- watermark -------------------------------------------------------
    if ftype == "watermark":
        out["title"] = t("findings.watermark.title")
        m = _WATERMARK_DATE_RE.search(desc)
        out["description"] = t(
            "findings.watermark.desc", date=m.group(1) if m else ""
        )
        return out

    # ---- custom patch ----------------------------------------------------
    if ftype == "custom_patch":
        out["title"] = t("findings.custom_patch.title")
        count = len(details)
        out["description"] = (
            t("findings.custom_patch.desc", count=count)
            if count else t("findings.custom_patch.title")
        )
        return out
    if ftype == "no_custom_patch":
        out["title"] = t("findings.no_custom_patch.title")
        out["description"] = t("findings.no_custom_patch.desc")
        return out

    # ---- system apps -----------------------------------------------------
    if ftype == "system_boot":
        out["title"] = t("findings.system_boot.title")
        out["description"] = t("findings.system_boot.desc")
        return out
    if ftype == "system":
        out["title"] = t("findings.system.title")
        out["description"] = t("findings.system.desc")
        return out

    # ---- permissions -----------------------------------------------------
    if ftype == "permissions":
        out["title"] = t("findings.permissions.title")
        out["description"] = t(
            "findings.permissions.desc", count=len(details)
        )
        return out

    # ---- components ------------------------------------------------------
    if ftype == "components":
        counts = dict.fromkeys(("activities", "services", "receivers", "providers"), "0")
        for name, val in _COMPONENT_RE.findall(desc):
            counts[name.lower()] = val
        out["title"] = t("findings.components.title")
        out["description"] = t("findings.components.desc", **counts)
        return out

    # ---- ads -------------------------------------------------------------
    if ftype == "ads":
        out["title"] = t("findings.ads.title")
        networks = _join_details(details)
        out["description"] = (
            t("findings.ads.desc", networks=networks)
            if networks else t("findings.ads.title")
        )
        return out
    if ftype == "no_ads":
        out["title"] = t("findings.no_ads.title")
        out["description"] = t("findings.no_ads.desc")
        return out

    # ---- in-app purchases ------------------------------------------------
    if ftype == "iap":
        out["title"] = t("findings.iap.title")
        first = str(details[0]) if details else ""
        if "BILLING" in first or "billing" in first.lower():
            out["description"] = t("findings.iap.desc_manifest")
        else:
            vendor = first
            name = str(details[1]) if len(details) > 1 else ""
            out["description"] = t(
                "findings.iap.desc_class", vendor=vendor, name=name
            )
        return out
    if ftype == "no_iap":
        out["title"] = t("findings.no_iap.title")
        out["description"] = t("findings.no_iap.desc")
        return out

    # ---- repack / integrity ---------------------------------------------
    if ftype == "repack_testkey":
        out["title"] = t("findings.repack_testkey.title")
        out["description"] = t("findings.repack_testkey.desc")
        return out
    if ftype == "repack_v1_only":
        out["title"] = t("findings.repack_v1_only.title")
        out["description"] = t("findings.repack_v1_only.desc")
        return out

    # ---- license ---------------------------------------------------------
    if ftype in ("license", "license_packed"):
        if color == "red" or "PairIP" in title or "PairIP" in desc:
            # PairIP-packed license (not statically patchable).
            m = _PAIRIP_RE.search(desc)
            if m:
                out["title"] = t("findings.license_pairip.title")
                out["description"] = t(
                    "findings.license_pairip.desc", name=m.group(1)
                )
            else:
                out["title"] = t("findings.license_packed.title")
                out["description"] = t("findings.license_packed.desc")
            return out
        out["title"] = t("findings.license.title")
        m = _CLASS_DESC_RE.match(desc)
        if m and m.group(1) == "Activity":
            out["description"] = t(
                "findings.license.desc_activity", name=m.group(2)
            )
        elif m:
            out["description"] = t(
                "findings.license.desc_class", name=m.group(2)
            )
        return out
    if ftype == "no_license":
        out["title"] = t("findings.no_license.title")
        out["description"] = t("findings.no_license.desc")
        return out

    # ---- native triage ---------------------------------------------------
    if ftype == "native_root":
        out["title"] = t("findings.native_root.title")
        out["description"] = t(
            "findings.native_root.desc", markers=_join_details(details)
        )
        return out
    if ftype == "native_drm":
        out["title"] = t("findings.native_drm.title")
        out["description"] = t(
            "findings.native_drm.desc", markers=_join_details(details)
        )
        return out
    if ftype == "native_packer":
        out["title"] = t("findings.native_packer.title")
        out["description"] = t(
            "findings.native_packer.desc", markers=_join_details(details)
        )
        return out

    # ---- packer ----------------------------------------------------------
    if ftype == "packer":
        name = title[len("Packed: "):] if title.startswith("Packed: ") else title
        out["title"] = t("findings.packer.title", name=name)
        low = desc.lower()
        if "still readable" in low:
            out["description"] = t("findings.packer.desc_readable")
        elif "obfuscation" in low:
            out["description"] = t("findings.packer.desc_obfuscation")
        else:
            out["description"] = t("findings.packer.desc_protector")
        return out
    if ftype == "no_packer":
        out["title"] = t("findings.no_packer.title")
        out["description"] = t("findings.no_packer.desc")
        return out

    # ---- root detection --------------------------------------------------
    if ftype == "root_detection":
        out["title"] = t("findings.root_detection.title")
        low = desc.lower()
        if color == "red":
            m = _MATCHED_RE.search(desc)
            out["description"] = t(
                "findings.root_detection.desc_yes",
                matches=m.group(1) if m else "",
            )
        elif "only bundled sdks" in low:
            m = _PAREN_RE.search(desc)
            out["description"] = t(
                "findings.root_detection.desc_sdk",
                sdks=m.group(1) if m else "",
            )
        elif "incidental" in low:
            out["description"] = t(
                "findings.root_detection.desc_strings"
            )
        else:
            out["description"] = t("findings.root_detection.desc_no")
        return out

    # ---- lucky patcher detection ----------------------------------------
    if ftype == "lp_detection":
        if color == "red" or title.endswith("Detected"):
            m = _MATCHED_RE.search(desc)
            out["title"] = t("findings.lp_detected.title")
            out["description"] = t(
                "findings.lp_detected.desc",
                matches=m.group(1) if m else "",
            )
        else:
            out["title"] = t("findings.lp_detection.title")
            out["description"] = t("findings.lp_detection.desc_no")
        return out

    # ---- server-side / native integrity limits --------------------------
    # These ``limit_*`` findings are emitted in English by
    # ``scanner/checks/integrity_limit_check.py``; localize them here so the
    # caution block renders in the UI language. ``details[0]`` carries the
    # detected class / marker (``{name}``); ``limit_defense_in_depth`` uses
    # ``{count}`` + ``{names}`` instead.
    if ftype.startswith("limit_"):
        suffix = ftype[len("limit_"):]
        if suffix == "defense_in_depth":
            out["title"] = t("findings.limit_defense_in_depth.title")
            out["description"] = t(
                "findings.limit_defense_in_depth.desc",
                count=len(details),
                names=_join_details(details),
            )
        else:
            out["title"] = t(f"findings.{ftype}.title")
            name = str(details[0]) if details else ""
            out["description"] = t(f"findings.{ftype}.desc", name=name)
        return out

    # Unknown type — leave the finding untouched.
    return out


def localize_finding(finding: dict) -> dict:
    """Return a translated copy of a single finding (never mutates input)."""
    if not isinstance(finding, dict):
        return finding
    try:
        return _localize_one(finding)
    except Exception:
        # Honest degradation: keep the original English finding on any error.
        return dict(finding)


def localize_findings(findings: list[dict]) -> list[dict]:
    """Return a new list with each finding localized for the current language."""
    if not findings:
        return []
    return [localize_finding(f) for f in findings]
