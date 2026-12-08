"""Coverage gate — enforce a minimum test coverage threshold on `src/`.

Usage:
    python tools/scripts/coverage_gate.py            # default threshold 70%
    python tools/scripts/coverage_gate.py --threshold 80
    python tools/scripts/coverage_gate.py --fast     # run with -q (no -v noise)
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable

DEFAULT_THRESHOLD = 70  # tune upward as coverage improves


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Enforce minimum coverage on src/.")
    parser.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_THRESHOLD,
        help="minimum total coverage percent (default: %(default)s)",
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        help="run pytest quietly (-q)",
    )
    args = parser.parse_args(argv)

    # pytest-cov must be available (it is in the [test] optional deps).
    cmd = [
        PY, "-m", "pytest",
        "src/tests",
        f"--cov={ROOT / 'src'}",
        "--cov-report=term",
        "--cov-report=xml",
        "-q" if args.fast else "-v",
    ]
    print(f"Running coverage gate (threshold >= {args.threshold}%) ...")
    proc = subprocess.run(cmd, cwd=str(ROOT))  # noqa: S603

    if proc.returncode != 0:
        print("COVERAGE GATE FAILED: pytest did not exit 0")
        return 1

    # Parse the "TOTAL" line from the term report to get overall coverage.
    # Re-run with --cov-report=term to capture stdout is simpler than parsing xml;
    # we instead parse coverage.xml produced above.
    try:
        import xml.etree.ElementTree as ET
        cov_path = ROOT / "coverage.xml"
        tree = ET.parse(cov_path)
        root = tree.getroot()
        # coverage.py XML: <coverage ...><sources><package ...><classes><class ...>
        lines_el = root.find(".//lines")
        if lines_el is None:
            print("COVERAGE GATE FAILED: could not read coverage.xml")
            return 1
        covered = int(lines_el.get("covered", "0"))
        total = int(lines_el.get("num", "0"))
        pct = (covered / total * 100) if total else 0.0
    except Exception as e:
        print(f"COVERAGE GATE FAILED: cannot parse coverage.xml: {e}")
        return 1

    print(f"Coverage: {covered}/{total} lines = {pct:.2f}%  (threshold {args.threshold}%)")
    if pct < args.threshold:
        print("COVERAGE GATE FAILED: coverage below threshold")
        return 1
    print("COVERAGE GATE PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
