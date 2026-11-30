"""
Custom-patch matcher — rank chelpus patch candidates for a loaded app.

LP Android parity: before listing custom patches for an app, LP matches the
loaded app's identity (package name + version) against its patch repository
and shows only compatible patches. The chelpus listing is keyed by app *name*,
so candidates are gathered by name/package search elsewhere and then ranked
here.

Ranking (best first):
    0  exact package + exact version
    1  exact package (version differs or unknown)
    2  name similarity only (package could not be confirmed)

A candidate whose package is known and differs from the app's package is
dropped — we never claim a patch is compatible when we can prove it is not.
This module is pure (no network) so it is fully unit-testable.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# Tokens too generic to drive a name match on their own.
_STOPWORDS = frozenset({
    "app", "apps", "apk", "the", "and", "for", "pro", "mod", "modded",
    "premium", "unlock", "unlocked", "patch", "custom",
})


@dataclass
class AppIdentity:
    """Identity of the loaded APK used to match patches."""

    package: str = ""
    name: str = ""
    version: str = ""


def normalize_version(version: str) -> str:
    """Normalize a version string for comparison (case/space/v-prefix)."""
    v = (version or "").strip().lower()
    if v[:1] in ("v", "v "):
        v = v[1:]
    return v.strip()


def _tokens(text: str) -> set[str]:
    """Lowercase alphanumeric tokens minus stopwords."""
    parts = re.split(r"[^a-z0-9]+", (text or "").lower())
    return {p for p in parts if p and p not in _STOPWORDS}


def _name_similarity(a: str, b: str) -> float:
    """Jaccard similarity of the meaningful tokens of two names (0..1)."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def rank_matches(
    identity: AppIdentity, candidates: list[dict],
) -> list[dict]:
    """Return candidates compatible with ``identity``, best match first.

    Each candidate is a dict that may carry ``package`` and ``version`` keys
    (as produced by the patch downloader). Candidates are returned in ranked
    order; the input list is not mutated.
    """
    want_pkg = (identity.package or "").strip()
    want_ver = normalize_version(identity.version)
    want_name = identity.name or ""

    scored: list[tuple[int, float, int, dict]] = []
    for idx, cand in enumerate(candidates):
        pkg = (cand.get("package") or "").strip()
        # Drop candidates we can positively rule out.
        if want_pkg and pkg and pkg != want_pkg:
            continue

        if want_pkg and pkg == want_pkg:
            cand_ver = normalize_version(cand.get("version", ""))
            tier = 0 if want_ver and cand_ver and cand_ver == want_ver else 1
            sim = 1.0
        else:
            # No confirmed package — fall back to name similarity.
            sim = _name_similarity(want_name, cand.get("name", ""))
            if sim <= 0.0:
                continue
            tier = 2

        scored.append((tier, -sim, idx, cand))

    scored.sort(key=lambda t: (t[0], t[1], t[2]))
    return [cand for *_, cand in scored]
