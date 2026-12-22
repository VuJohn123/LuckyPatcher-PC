"""Tests for tools/scripts/reproducible_check.py (W7).

Reproducible-build checks are Report+Warn: these tests assert the underlying
determinism contracts hold and that the check functions never raise.
"""
from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
for _p in (str(_ROOT / "tools" / "scripts"), str(_ROOT / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import reproducible_check  # noqa: E402
from _apk_factory import make_apk  # noqa: E402

VERSION = "5.8.0"


# ---------------------------------------------------------------------------
# version single source of truth
# ---------------------------------------------------------------------------
def test_source_version_is_5_8_0():
    assert reproducible_check._source_version() == VERSION


def test_pyproject_matches_source():
    data = tomllib.loads(
        (_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    assert data["project"]["version"] == VERSION


def test_version_json_matches_source():
    data = json.loads(
        (_ROOT / "version.json").read_text(encoding="utf-8")
    )
    assert data["version"] == VERSION


# ---------------------------------------------------------------------------
# artifact determinism (same seed -> same bytes)
# ---------------------------------------------------------------------------
def test_apk_factory_deterministic_same_seed(tmp_path):
    a = tmp_path / "a.apk"
    b = tmp_path / "b.apk"
    make_apk(a, size_mb=1, dex_count=1, seed=4242)
    make_apk(b, size_mb=1, dex_count=1, seed=4242)
    assert a.read_bytes() == b.read_bytes()


def test_apk_factory_differs_with_seed(tmp_path):
    a = tmp_path / "a.apk"
    b = tmp_path / "b.apk"
    make_apk(a, size_mb=1, dex_count=1, seed=1)
    make_apk(b, size_mb=1, dex_count=1, seed=2)
    assert a.read_bytes() != b.read_bytes()


# ---------------------------------------------------------------------------
# check functions never raise (report-only contract)
# ---------------------------------------------------------------------------
def _reset():
    reproducible_check.REPORT.clear()
    reproducible_check.ISSUES.clear()


def test_check_version_consistency_does_not_raise():
    _reset()
    reproducible_check.check_version_consistency()


def test_check_apk_factory_determinism_does_not_raise():
    _reset()
    reproducible_check.check_apk_factory_determinism()


def test_scan_nondeterminism_does_not_raise():
    _reset()
    reproducible_check._scan_for_nondeterminism()


def test_check_install_metadata_does_not_raise():
    _reset()
    reproducible_check.check_install_metadata()


# ---------------------------------------------------------------------------
# main returns 0 (soft gate contract)
# ---------------------------------------------------------------------------
def test_main_returns_zero():
    _reset()
    assert reproducible_check.main() == 0
