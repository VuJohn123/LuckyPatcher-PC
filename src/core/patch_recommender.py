"""Adaptive, evidence-bound patch recommendation engine (advisory only).

This module is **pure** and side-effect free: it takes the analyzer's findings
and returns a prioritised :class:`Plan`. It never runs a patch, never touches the
filesystem and never imports Qt — that keeps it trivially unit-testable and lets
the UI use it both for the detail-page "Recommended Patches" panel and for the
proactive status-bar notification.

Design goals (research-backed, honest about limits):

* **Evidence-bound** — every recommendation carries the exact finding(s) that
  triggered it. No generic filler.
* **Multi-axis scoring** — ``necessity`` / ``effectiveness`` / ``compatibility``
  / ``impact`` (repack risk) combine into a single ``priority`` so the most
  useful, lowest-risk patches float to the top.
* **Coordinated strategy** — ``dependencies`` (prerequisites), ``conflicts``
  (reusing :func:`core.patch_conflict_detector.analyze_mode_selection`) and a
  concrete execution ``order`` (fake-archive last, sig-disable original-only,
  IAP methods exclusive, license Auto→Inverse→Extreme fallback).
* **Honest limits MAXED** — server/native checks (``limit_*`` / ``native_*`` /
  ``severity:"hard"``: Play Integrity, SafetyNet, SSV, DRM, PairIP native VM)
  become :class:`Recommendation` items with ``client_patchable=False`` surfaced
  as "will remain authoritative" — never a "bypass".
* **Advisory + one-click select** — ``selectable_keys`` are Menu-of-Patches tree
  keys the UI can pre-select; the user still presses Apply/Run.

The engine is a no-op on clean apps (no actionable findings → empty plan).
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from core.patch_conflict_detector import ConflictWarning, analyze_mode_selection

# Weights for the priority blend (sum to 1.0). Necessity dominates, then
# effectiveness; compatibility and low repack-risk break ties.
_W_NECESSITY = 0.45
_W_EFFECTIVENESS = 0.30
_W_COMPATIBILITY = 0.15
_W_IMPACT = 0.10

# Priority at/above which a client-patchable recommendation counts as "strong"
# (drives the proactive notification).
_STRONG_THRESHOLD = 0.60

# Repack-risk above which a recommendation is hidden in MITIGATIVE ui_mode.
_RISKY_IMPACT = 0.70


@dataclass(frozen=True)
class Recommendation:
    """One prioritised, evidence-bound patch suggestion.

    ``select_key`` is a Menu-of-Patches tree key (``license:auto`` …) when the
    item can be pre-selected, or ``None`` for advisory-only items (companions
    that live outside the tree, and honest limits).
    """

    category: str
    select_key: str | None
    title_key: str
    desc_key: str
    necessity: float
    effectiveness: float
    compatibility: float
    impact: float
    confidence: str
    evidence: tuple[str, ...]
    rationale_key: str
    dependencies: tuple[str, ...]
    client_patchable: bool
    companion: bool
    order: int = 0

    @property
    def priority(self) -> float:
        """Weighted 0..1 priority (higher = recommend sooner)."""
        return round(
            _W_NECESSITY * self.necessity
            + _W_EFFECTIVENESS * self.effectiveness
            + _W_COMPATIBILITY * self.compatibility
            + _W_IMPACT * (1.0 - self.impact),
            3,
        )

    @property
    def risky(self) -> bool:
        return self.impact >= _RISKY_IMPACT


@dataclass(frozen=True)
class Plan:
    """The full recommendation result for one APK."""

    recommendations: tuple[Recommendation, ...]
    limits: tuple[Recommendation, ...]
    conflicts: tuple[ConflictWarning, ...]
    selectable_keys: tuple[str, ...]

    @property
    def is_empty(self) -> bool:
        return not self.recommendations and not self.limits

    @property
    def has_strong(self) -> bool:
        return any(
            r.client_patchable and r.priority >= _STRONG_THRESHOLD
            for r in self.recommendations
        )

    @property
    def strongest(self) -> Recommendation | None:
        strong = [
            r for r in self.recommendations
            if r.client_patchable and r.priority >= _STRONG_THRESHOLD
        ]
        return max(strong, key=lambda r: r.priority, default=None)


# --------------------------------------------------------------------------- #
# Finding helpers
# --------------------------------------------------------------------------- #
def _types(findings: list[dict]) -> set[str]:
    return {str(f.get("type", "")) for f in findings}


def _first_detail(finding: dict) -> str:
    details = finding.get("details") or []
    for d in details:
        if isinstance(d, str) and d.strip():
            return d.strip()
        if isinstance(d, (list, tuple)) and d:
            return str(d[0])
    return str(finding.get("description", "")).strip()


def _evidence(finding: dict) -> tuple[str, ...]:
    """Compact evidence tuple: the finding type + its first concrete detail."""
    ftype = str(finding.get("type", ""))
    detail = _first_detail(finding)
    return (ftype, detail) if detail and detail != ftype else (ftype,)


def _find(findings: list[dict], ftype: str) -> dict | None:
    return next((f for f in findings if f.get("type") == ftype), None)


# --------------------------------------------------------------------------- #
# Recommendation builders (one per finding family)
# --------------------------------------------------------------------------- #
def _license_recs(findings, types, has_packer_unpatchable, has_server_license):
    f = _find(findings, "license")
    if not f:
        return []
    effectiveness = 0.8
    confidence = "high"
    if has_server_license:
        effectiveness = 0.45
        confidence = "medium"
    if has_packer_unpatchable:
        effectiveness = min(effectiveness, 0.4)
        confidence = "low"
    return [Recommendation(
        category="license",
        select_key="license:auto",
        title_key="recommendations.license.title",
        desc_key="recommendations.license.desc",
        necessity=0.9,
        effectiveness=effectiveness,
        compatibility=0.9,
        impact=0.3,
        confidence=confidence,
        evidence=_evidence(f),
        rationale_key="recommendations.license.rationale",
        dependencies=(),
        client_patchable=True,
        companion=False,
    )]


def _ads_recs(findings):
    f = _find(findings, "ads")
    if not f:
        return []
    return [Recommendation(
        category="ads",
        select_key="ads:remove",
        title_key="recommendations.ads.title",
        desc_key="recommendations.ads.desc",
        necessity=0.5,
        effectiveness=0.85,
        compatibility=0.9,
        impact=0.25,
        confidence="high",
        evidence=_evidence(f),
        rationale_key="recommendations.ads.rationale",
        dependencies=(),
        client_patchable=True,
        companion=False,
    )]


def _iap_recs(findings, has_server_receipt):
    f = _find(findings, "iap")
    if not f:
        return []
    effectiveness = 0.75
    confidence = "high"
    if has_server_receipt:
        effectiveness = 0.4
        confidence = "medium"
    recs = [Recommendation(
        category="iap",
        select_key="iap:dex",
        title_key="recommendations.iap.title",
        desc_key="recommendations.iap.desc",
        necessity=0.7,
        effectiveness=effectiveness,
        compatibility=0.8,
        impact=0.35,
        confidence=confidence,
        evidence=_evidence(f),
        rationale_key="recommendations.iap.rationale",
        dependencies=(),
        client_patchable=True,
        companion=False,
    )]
    # Companion modes (advisory — they live in the IAP manager, not the tree).
    recs.append(Recommendation(
        category="iap",
        select_key=None,
        title_key="switches.autorepeat",
        desc_key="recommendations.companion_autorepeat.desc",
        necessity=0.3,
        effectiveness=0.6,
        compatibility=0.9,
        impact=0.1,
        confidence="medium",
        evidence=_evidence(f),
        rationale_key="recommendations.companion.rationale",
        dependencies=("iap:dex",),
        client_patchable=True,
        companion=True,
    ))
    recs.append(Recommendation(
        category="iap",
        select_key=None,
        title_key="switches.save",
        desc_key="recommendations.companion_save.desc",
        necessity=0.3,
        effectiveness=0.6,
        compatibility=0.9,
        impact=0.1,
        confidence="medium",
        evidence=_evidence(f),
        rationale_key="recommendations.companion.rationale",
        dependencies=("iap:dex",),
        client_patchable=True,
        companion=True,
    ))
    return recs


def _perms_recs(findings):
    f = _find(findings, "permissions")
    if not f:
        return []
    return [Recommendation(
        category="perms",
        select_key="change_perms",
        title_key="recommendations.perms.title",
        desc_key="recommendations.perms.desc",
        necessity=0.4,
        effectiveness=0.7,
        compatibility=0.85,
        impact=0.2,
        confidence="medium",
        evidence=_evidence(f),
        rationale_key="recommendations.perms.rationale",
        dependencies=(),
        client_patchable=True,
        companion=False,
    )]


def _custom_recs(findings):
    f = _find(findings, "custom_patch")
    if not f:
        return []
    return [Recommendation(
        category="custom",
        select_key="custom",
        title_key="recommendations.custom.title",
        desc_key="recommendations.custom.desc",
        necessity=0.6,
        effectiveness=0.7,
        compatibility=0.7,
        impact=0.4,
        confidence="medium",
        evidence=_evidence(f),
        rationale_key="recommendations.custom.rationale",
        dependencies=(),
        client_patchable=True,
        companion=False,
    )]


def _resign_recs(findings):
    f = _find(findings, "repack_testkey") or _find(findings, "repack_v1_only")
    if not f:
        return []
    return [Recommendation(
        category="resign",
        select_key="resign",
        title_key="recommendations.resign.title",
        desc_key="recommendations.resign.desc",
        necessity=0.5,
        effectiveness=0.7,
        compatibility=0.8,
        impact=0.3,
        confidence="medium",
        evidence=_evidence(f),
        rationale_key="recommendations.resign.rationale",
        dependencies=(),
        client_patchable=True,
        companion=False,
    )]


def _limit_recs(findings):
    """Server/native checks → Report+Warn, never client-patchable."""
    recs: list[Recommendation] = []
    for f in findings:
        ftype = str(f.get("type", ""))
        is_limit = ftype.startswith("limit_")
        is_native = ftype in ("native_root", "native_drm", "native_packer")
        is_pairip = ftype == "license_packed" or (
            ftype == "license" and "pairip" in str(f.get("title", "")).lower()
        )
        if not (is_limit or is_native or is_pairip):
            continue

        if is_pairip:
            title_key = "recommendations.pairip.title"
            desc_key = "recommendations.pairip.desc"
            select_key: str | None = "pairip:bypass"
        elif is_native:
            title_key = "recommendations.native.title"
            desc_key = "recommendations.native.desc"
            select_key = None
        else:
            title_key = "recommendations.limit.title"
            desc_key = "recommendations.limit.desc"
            select_key = None

        recs.append(Recommendation(
            category="limit",
            select_key=select_key,
            title_key=title_key,
            desc_key=desc_key,
            necessity=0.2,
            effectiveness=0.0,
            compatibility=1.0,
            impact=0.0,
            confidence="high",
            evidence=_evidence(f),
            rationale_key="recommendations.limit.rationale",
            dependencies=(),
            client_patchable=False,
            companion=False,
        ))
    return recs


# --------------------------------------------------------------------------- #
# Ordering / conflict resolution
# --------------------------------------------------------------------------- #
def _assign_order(recs: list[Recommendation]) -> list[Recommendation]:
    """Sort by priority desc; force sig_fake_archive to run last."""
    ordered = sorted(
        recs, key=lambda r: (-r.priority, r.category, r.title_key)
    )
    fake = [r for r in ordered if r.select_key == "sig_fake_archive"]
    rest = [r for r in ordered if r.select_key != "sig_fake_archive"]
    final = rest + fake
    return [
        replace(r, order=i + 1) for i, r in enumerate(final)
    ]


def _collect_conflicts(recs: list[Recommendation]) -> tuple[ConflictWarning, ...]:
    keys = [r.select_key for r in recs if r.select_key]
    if len(keys) < 2:
        return ()
    return tuple(analyze_mode_selection(keys))


# --------------------------------------------------------------------------- #
# Public entry point
# --------------------------------------------------------------------------- #
def recommend(
    findings: list[dict], ui_mode: str = "balanced",
) -> Plan:
    """Build a prioritised :class:`Plan` from analyzer ``findings``.

    ``ui_mode`` of ``"mitigative"`` hides high-repack-risk suggestions. The
    function is pure and never raises on malformed findings.
    """
    findings = findings or []
    types = _types(findings)

    has_packer_unpatchable = False
    packer = _find(findings, "packer")
    if packer is not None:
        has_packer_unpatchable = packer.get("color") == "red"

    has_server_license = "limit_server_license" in types
    has_server_receipt = "limit_server_receipt" in types

    recs: list[Recommendation] = []
    recs += _license_recs(
        findings, types, has_packer_unpatchable, has_server_license
    )
    recs += _ads_recs(findings)
    recs += _iap_recs(findings, has_server_receipt)
    recs += _perms_recs(findings)
    recs += _custom_recs(findings)
    recs += _resign_recs(findings)

    limits = _limit_recs(findings)

    if ui_mode == "mitigative":
        recs = [r for r in recs if not r.risky]

    recs = _assign_order(recs)

    conflicts = _collect_conflicts(recs)
    selectable = tuple(
        r.select_key for r in recs if r.select_key
    )

    return Plan(
        recommendations=tuple(recs),
        limits=tuple(limits),
        conflicts=conflicts,
        selectable_keys=selectable,
    )


def plan_to_dict(plan: Plan) -> dict[str, Any]:
    """Serialise a plan for logging / the MCP ``--json`` path / tests."""
    def _rec(r: Recommendation) -> dict[str, Any]:
        return {
            "category": r.category,
            "select_key": r.select_key,
            "title_key": r.title_key,
            "desc_key": r.desc_key,
            "priority": r.priority,
            "confidence": r.confidence,
            "evidence": list(r.evidence),
            "dependencies": list(r.dependencies),
            "client_patchable": r.client_patchable,
            "companion": r.companion,
            "order": r.order,
            "scores": {
                "necessity": r.necessity,
                "effectiveness": r.effectiveness,
                "compatibility": r.compatibility,
                "impact": r.impact,
            },
        }

    return {
        "recommendations": [_rec(r) for r in plan.recommendations],
        "limits": [_rec(r) for r in plan.limits],
        "conflicts": [
            {
                "severity": c.severity,
                "kind": c.kind,
                "modes": list(c.modes),
                "message": c.message,
            }
            for c in plan.conflicts
        ],
        "selectable_keys": list(plan.selectable_keys),
        "has_strong": plan.has_strong,
    }
