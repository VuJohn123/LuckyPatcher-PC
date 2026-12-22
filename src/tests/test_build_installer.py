"""Tests for tools/scripts/build_installer.py (W8).

Report+Warn only: these tests validate the spec file is well-formed and that
the builder's --no-build (dry-run) contract never raises and returns 0.
They do NOT run the slow full PyInstaller build.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
for _p in (str(_ROOT / "tools" / "scripts"), str(_ROOT / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import build_installer  # noqa: E402

VERSION = "5.8.0"


def test_source_version_is_5_8_0():
    assert build_installer._source_version() == VERSION


def test_spec_file_is_valid_python():
    tree = ast.parse(
        build_installer.SPEC_FILE.read_text(encoding="utf-8")
    )
    calls = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                calls.add(func.id)
    for required in ("Analysis", "EXE", "COLLECT"):
        assert required in calls, f"spec missing {required}"


def test_validate_spec_returns_true():
    assert build_installer.validate_spec() is True


def test_build_no_build_returns_ok_dict():
    result = build_installer.build(VERSION, no_build=True)
    assert result["version"] == VERSION
    assert result["pyinstaller"] is not None  # PyInstaller installed locally
    assert result["ok"] is True
    assert result["returncode"] is None


def test_main_returns_zero_no_build():
    sys.argv = ["build_installer.py", "--no-build"]
    rc = build_installer.main(argv=["--no-build"])
    assert rc == 0


def test_report_contains_ok_or_issue_lines():
    # After main runs, REPORT/ISSUES are lists of strings.
    assert isinstance(build_installer.REPORT, list)
    assert isinstance(build_installer.ISSUES, list)
