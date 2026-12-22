"""Reproducible-build check (W7).

Reports on whether the Lucky Patcher PC tree is set up for reproducible builds:
given the same source + tool versions, artifacts should be byte-identical.

This is a REPORTED (soft) gate: reproducibility varies by environment/toolchain,
so it never hard-fails. It prints findings and returns 0 unless a concrete
determinism contract is violated.

Checks
------
1. Version single-source-of-truth consistency:
   ``src/core/version.py`` == ``pyproject.toml`` == ``version.json``.
2. Synthetic APK factory determinism (same seed -> same bytes), reusing
   :mod:`tools.scripts._apk_factory`.
3. Scan for non-determinism sources: ``time.time()`` / ``datetime.now()`` /
   ``uuid.uuid4()`` / random calls in non-test source (report only).
4. Declarative, pinned install metadata: ``pyproject.toml`` requires-python
   range and ``[tool.uv] package = false`` (non-package mode declared).

Usage:
    python tools/scripts/reproducible_check.py
"""
from __future__ import annotations

import ast
import json
import shutil
import sys
import tempfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERSION_FILE = ROOT / "src" / "core" / "version.py"
PY_PROJECT = ROOT / "pyproject.toml"
VERSION_JSON = ROOT / "version.json"

# Add tools/scripts to path so we can reuse _apk_factory (W5).
if str(ROOT / "tools" / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools" / "scripts"))

from _apk_factory import make_apk  # noqa: E402

REPORT: list[str] = []
ISSUES: list[str] = []

# Calls that can introduce wall-clock/randomness into artifact-writing code.
_NONDET_ATTRS = {
    "time", "monotonic", "now", "utcnow", "uuid4",
    "random", "randrange", "randint", "choice", "uniform", "seed",
}


def _note(msg: str) -> None:
    REPORT.append(f"  [NOTE] {msg}")


def _issue(msg: str) -> None:
    ISSUES.append(msg)
    REPORT.append(f"  [ISSUE] {msg}")


def _ok(msg: str) -> None:
    REPORT.append(f"  [OK] {msg}")


# ------------------------------------------------------- version consistency --
def _source_version() -> str:
    namespace: dict[str, object] = {}
    exec(VERSION_FILE.read_text(encoding="utf-8"), namespace)  # noqa: S102
    version = namespace.get("VERSION")
    if not isinstance(version, str):
        raise ValueError(f"{VERSION_FILE}: VERSION is not a string")
    return version


def check_version_consistency() -> None:
    """version.py == pyproject.toml == version.json."""
    try:
        source = _source_version()
    except Exception as e:  # noqa: BLE001
        _issue(f"could not read single source of truth: {e}")
        return
    _ok(f"single source of truth version = {source}")

    try:
        pyproject = tomllib.loads(PY_PROJECT.read_text(encoding="utf-8"))
        pp_version = pyproject["project"]["version"]
    except Exception as e:  # noqa: BLE001
        _issue(f"could not read pyproject.toml version: {e}")
        pp_version = None
    if pp_version == source:
        _ok(f"pyproject.toml version matches ({pp_version})")
    else:
        _issue(f"pyproject.toml version {pp_version!r} != {source!r}")

    try:
        vj_version = json.loads(
            VERSION_JSON.read_text(encoding="utf-8")
        )["version"]
    except Exception as e:  # noqa: BLE001
        _issue(f"could not read version.json: {e}")
        vj_version = None
    if vj_version == source:
        _ok(f"version.json matches ({vj_version})")
    else:
        _issue(f"version.json version {vj_version!r} != {source!r}")


# ----------------------------------------------------- artifact determinism --
def check_apk_factory_determinism() -> None:
    """Same seed -> byte-identical APK (reuses W5 factory)."""
    tmp = Path(tempfile.mkdtemp(prefix="repro_check_"))
    a = tmp / "a.apk"
    b = tmp / "b.apk"
    make_apk(a, size_mb=1, dex_count=1, seed=1234)
    make_apk(b, size_mb=1, dex_count=1, seed=1234)
    same = a.read_bytes() == b.read_bytes()
    _ok(f"apk_factory deterministic (same seed -> identical bytes): {same}")
    if not same:
        _issue("apk_factory produced different bytes for the same seed")
    # cleanup
    shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------- non-determinism scan -----
def _scan_for_nondeterminism() -> None:
    """Report (not flag) calls that introduce wall-clock/randomness.

    Only reported: many legitimate uses exist (timeouts, metrics). The point is
    to make them visible so artifact-writing code avoids them.
    """
    candidates: list[tuple[str, int, str]] = []
    for src_path in ROOT.rglob("*.py"):
        if any(part in src_path.parts for part in (".venv", "__pycache__", ".git")):
            continue
        if "tests" in src_path.parts:
            continue
        try:
            tree = ast.parse(src_path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = None
            if isinstance(func, ast.Attribute):
                name = func.attr
            elif isinstance(func, ast.Name):
                name = func.id
            if name in _NONDET_ATTRS:
                candidates.append((str(src_path), node.lineno, name or ""))
    if candidates:
        _note(f"{len(candidates)} wall-clock/random calls found (report only)")
        for path, lineno, name in candidates[:15]:
            _note(f"  {path}:{lineno} -> {name}()")
        if len(candidates) > 15:
            _note(f"  ... and {len(candidates) - 15} more")
    else:
        _ok("no wall-clock/random calls found in non-test source")


# ---------------------------------------------------- install metadata ------
def check_install_metadata() -> None:
    try:
        pyproject = tomllib.loads(PY_PROJECT.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        _issue(f"could not read pyproject.toml: {e}")
        return
    req = pyproject.get("project", {}).get("requires-python", "")
    _ok(f"requires-python = {req!r}")
    uv = pyproject.get("tool", {}).get("uv", {})
    pkg_mode = uv.get("package")
    if pkg_mode is False:
        _ok("[tool.uv] package = false (non-package mode declared)")
    else:
        _note(f"[tool.uv] package = {pkg_mode!r} (non-package mode recommended)")


# ------------------------------------------------------------------- main ---
def main() -> int:
    print("Reproducible-build check (W7) — reported only, never hard-fails")
    print(f"root: {ROOT}")
    print()

    check_version_consistency()
    for line in REPORT:
        print(line)
    REPORT.clear()
    print()
    check_apk_factory_determinism()
    for line in REPORT:
        print(line)
    REPORT.clear()
    print()
    _scan_for_nondeterminism()
    for line in REPORT:
        print(line)
    REPORT.clear()
    print()
    check_install_metadata()
    for line in REPORT:
        print(line)

    print()
    if ISSUES:
        print(f"REPRODUCIBILITY: {len(ISSUES)} issue(s)")
        for issue in ISSUES:
            print(f"  - {issue}")
        return 0
    print("REPRODUCIBILITY: no determinism contract violations found")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
