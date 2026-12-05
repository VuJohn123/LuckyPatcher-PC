"""Download the Java tools Lucky Patcher PC needs (apktool, smali, baksmali, signer).

Usage:
    python tools/scripts/fetch_tools.py
    python tools/scripts/fetch_tools.py --all
    python tools/scripts/fetch_tools.py --offline
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from core.tool_setup import (  # noqa: E402
    bin_dir,
    ensure_tools,
    failed_tools,
    missing_tools,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Download missing Lucky Patcher PC Java tools.",
    )
    parser.add_argument(
        "--tools-dir", help="tools directory (default: <repo>/tools)",
    )
    parser.add_argument(
        "--all", action="store_true",
        help="include optional tools (bundletool)",
    )
    parser.add_argument(
        "--offline", action="store_true",
        help="only report what is missing; never download",
    )
    args = parser.parse_args(argv)

    tools_dir = Path(args.tools_dir) if args.tools_dir else None
    missing = missing_tools(tools_dir, include_optional=args.all)
    if not missing:
        print(f"OK: all tools present in {bin_dir(tools_dir)}")
        return 0

    print(f"Missing: {', '.join(spec.key for spec in missing)}")
    if args.offline:
        print("Offline mode: nothing downloaded.")
        return 1

    result = ensure_tools(
        tools_dir, include_optional=args.all, log=print,
    )
    failed = failed_tools(result)
    for key, status in sorted(result.items()):
        print(f"  {key}: {status}")
    if failed:
        print(
            "ERROR: could not install: " + ", ".join(failed),
            file=sys.stderr,
        )
        print(
            "Check the network/GitHub access, then re-run this script.",
            file=sys.stderr,
        )
        return 1
    print(f"Tools ready in {bin_dir(tools_dir)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())