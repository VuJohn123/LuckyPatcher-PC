"""Validate assets/AdsBlockList.txt — format, duplicates, hosts derivation.

Thin CLI over :func:`patcher.ads_blocklist.validate_blocklist`. The Lucky Patcher PC
suite loads AdsBlockList.txt at patch time; a malformed entry (a duplicate, a
stray space, a non-hostname in ``[ALL_STRINGS]``) silently degrades coverage
or produces a bogus ``hosts.lp`` line. Run this before shipping a blocklist
edit. Exit code is 0 when the file is clean, 1 otherwise — safe for CI.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from patcher.ads_blocklist import validate_blocklist  # noqa: E402

DEFAULT_LIST = ROOT / "assets" / "AdsBlockList.txt"


def _cmd_check(args: argparse.Namespace) -> int:
    path = Path(args.file).resolve() if args.file else DEFAULT_LIST
    if not path.exists():
        print(f"ERROR file not found: {path}")
        return 1
    report = validate_blocklist(str(path))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1

    print(
        f"{report['path']}\n"
        f"  [HTTP]        {report['http']:>4} patterns\n"
        f"  [ALL_STRINGS] {report['strings']:>4} strings\n"
        f"  hosts entries {report['hosts']:>4}"
    )
    for message in report["warnings"]:
        print(f"WARN  {message}")
    for message in report["errors"]:
        print(f"ERROR {message}")
    if report["ok"]:
        print("OK")
        return 0
    print(f"FAILED ({len(report['errors'])} errors)")
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate the Lucky Patcher PC AdsBlockList.txt.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="validate the blocklist file")
    check.add_argument("--file", help="blocklist path (default assets/)")
    check.add_argument("--json", action="store_true", help="JSON report")
    check.set_defaults(func=_cmd_check)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (OSError, ValueError) as e:
        print(f"ERROR {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())