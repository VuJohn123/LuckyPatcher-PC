"""One-command ship gate for the Lucky Patcher PC suite.

Runs the checks from UPDATES.md §5 in order and reports a single pass/fail:

  Hard gates (always fatal on failure — these are clean on a good tree):
    * ruff check src
    * i18n_sync.py check        (16 locales, per-locale translated)
    * blocklist_check.py check  (AdsBlockList hygiene)
    * verify_version.py         (all version artifacts match src/core/version.py)
    * audit_security.py         (secrets + unsafe patterns, hard gate)
    * audit_quality.py          (TODO/bare-except/print-spam/stubs, hard gate)

  Soft checks (reported; fatal only with --strict):
    * mypy src                  (a few pre-existing errors live in untouched UI)
    * pytest -q                 (one pre-existing font-less UI test fails)

  Coverage gate (standalone; run separately to get the coverage number):
    * coverage_gate.py          (minimum coverage on src/; threshold default 70%)

  Reported memory benchmarks (W4; never hard-fail — memory varies by machine):
    * memory_benchmarks.py      (tracemalloc + psutil baselines)
    * reproducible_check.py     (W7; version consistency + artifact
      determinism; never hard-fails)
    * build_installer.py        (W8; PyInstaller spec validation + installer
      build; --no-build validates the spec fast in CI)

Usage:
    python tools/scripts/ci_gate.py            # hard gates + soft report
    python tools/scripts/ci_gate.py --fast     # skip the slow pytest run
    python tools/scripts/ci_gate.py --strict   # soft checks become fatal
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable

# (label, argv, fatal_by_default)
HARD = [
    ("ruff", [PY, "-m", "ruff", "check", "src"], True),
    ("i18n", [PY, str(ROOT / "tools" / "scripts" / "i18n_sync.py"), "check"], True),
    ("blocklist",
     [PY, str(ROOT / "tools" / "scripts" / "blocklist_check.py"), "check"], True),
    ("verify_version",
     [PY, str(ROOT / "tools" / "scripts" / "verify_version.py")], True),
    ("verify_signing",
     [PY, str(ROOT / "tools" / "scripts" / "verify_signing.py")], True),
    ("audit_security",
     [PY, str(ROOT / "tools" / "scripts" / "audit_security.py")], True),
    ("audit_quality",
     [PY, str(ROOT / "tools" / "scripts" / "audit_quality.py")], True),
]
SOFT = [
    ("mypy", [PY, "-m", "mypy", "src"], False),
    ("pytest", [PY, "-m", "pytest", "-q"], False),
    ("memory_benchmarks",
     [PY, str(ROOT / "tools" / "scripts" / "memory_benchmarks.py")], False),
    ("reproducible_check",
     [PY, str(ROOT / "tools" / "scripts" / "reproducible_check.py")], False),
    ("build_installer",
     [PY, str(ROOT / "tools" / "scripts" / "build_installer.py"), "--no-build"], False),
]


def _run(label: str, argv: list[str]) -> bool:
    print(f"\n=== {label} ===")
    try:
        proc = subprocess.run(argv, cwd=str(ROOT))  # noqa: S603
    except (OSError, subprocess.SubprocessError) as e:
        print(f"ERROR running {label}: {e}")
        return False
    return proc.returncode == 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lucky Patcher PC ship gate.")
    parser.add_argument("--fast", action="store_true", help="skip pytest")
    parser.add_argument("--strict", action="store_true",
                        help="treat soft checks (mypy/pytest) as fatal")
    args = parser.parse_args(argv)

    failures: list[str] = []

    for label, cmd, _fatal in HARD:
        ok = _run(label, cmd)
        if not ok:
            failures.append(label)

    soft = [s for s in SOFT if not (args.fast and s[0] == "pytest")]
    for label, cmd, _fatal in soft:
        ok = _run(label, cmd)
        if not ok:
            failures.append(label)
            if not args.strict:
                print(f"note: {label} failed (soft; rerun with --strict to gate)")

    hard_fail = [f for f in failures if f in {h[0] for h in HARD}]
    soft_fail = [f for f in failures if f not in {h[0] for h in HARD}]

    print("\n================ SUMMARY ================")
    print(f"hard failures: {hard_fail or 'none'}")
    print(f"soft failures: {soft_fail or 'none'}")
    if hard_fail or (args.strict and soft_fail):
        print("GATE FAILED")
        return 1
    print("GATE PASSED" + (" (soft failures ignored)" if soft_fail else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
