"""Test patch_matcher — pure ranking of chelpus candidates."""
from patcher.patch_matcher import (
    AppIdentity,
    normalize_version,
    rank_matches,
)


def _cand(name, version="", package="", url="u"):
    return {"name": name, "version": version, "package": package, "url": url}


# ============================================================
# normalize_version
# ============================================================
def test_normalize_version_strips_v_and_case():
    assert normalize_version("V2.36.10119") == "2.36.10119"
    assert normalize_version("  6.6 ") == "6.6"
    assert normalize_version("") == ""


# ============================================================
# ranking tiers
# ============================================================
def test_exact_package_and_version_ranks_first():
    ident = AppIdentity(package="com.x", version="1.0")
    cands = [
        _cand("X", version="2.0", package="com.x", url="a"),
        _cand("X", version="1.0", package="com.x", url="b"),
    ]
    out = rank_matches(ident, cands)
    assert out[0]["url"] == "b"


def test_exact_package_only_above_name_fallback():
    ident = AppIdentity(package="com.x", version="1.0", name="Cool App")
    cands = [
        _cand("Cool App", version="9.9", package="", url="nameonly"),
        _cand("Cool App", version="2.0", package="com.x", url="pkgonly"),
    ]
    out = rank_matches(ident, cands)
    assert out[0]["url"] == "pkgonly"


def test_mismatched_package_is_dropped():
    ident = AppIdentity(package="com.x", name="Cool App")
    cands = [
        _cand("Cool App", package="com.other", url="wrong"),
        _cand("Cool App", package="com.x", url="right"),
    ]
    out = rank_matches(ident, cands)
    assert [c["url"] for c in out] == ["right"]


def test_name_similarity_fallback_when_no_package():
    ident = AppIdentity(package="", name="Subway Surfers")
    cands = [
        _cand("Subway Surfers", url="hit"),
        _cand("Totally Different", url="miss"),
    ]
    out = rank_matches(ident, cands)
    assert [c["url"] for c in out] == ["hit"]


def test_empty_candidates_returns_empty():
    assert rank_matches(AppIdentity(package="com.x"), []) == []


def test_no_identity_no_candidates_dropped_all():
    # No package, no name tokens in common -> nothing survives.
    ident = AppIdentity(package="", name="")
    assert rank_matches(ident, [_cand("Something")]) == []


def test_rank_does_not_mutate_input():
    ident = AppIdentity(package="com.x", version="1.0")
    cands = [
        _cand("X", version="2.0", package="com.x", url="a"),
        _cand("X", version="1.0", package="com.x", url="b"),
    ]
    snapshot = [dict(c) for c in cands]
    rank_matches(ident, cands)
    assert cands == snapshot
