"""Download the Java tools Lucky Patcher PC needs (apktool, smali, baksmali, signer)
plus the platform-specific ``adb`` binary.

Usage:
    python tools/scripts/fetch_tools.py
    python tools/scripts/fetch_tools.py --all
    python tools/scripts/fetch_tools.py --offline
    python tools/scripts/fetch_tools.py --no-adb
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from core.tool_setup import (  # noqa: E402
    bin_dir,
    ensure_adb,
    ensure_tools,
    failed_tools,
    is_adb_installed,
    missing_tools,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Download missing Lucky Patcher PC tools (JARs + adb).",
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
    parser.add_argument(
        "--no-adb", action="store_true",
        help="skip downloading the adb (platform-tools) binary",
    )
    args = parser.parse_args(argv)

    tools_dir = Path(args.tools_dir) if args.tools_dir else None
    missing = missing_tools(tools_dir, include_optional=args.all)
    adb_missing = not args.no_adb and not is_adb_installed(tools_dir)
    if not missing and not adb_missing:
        print(f"OK: all tools present in {bin_dir(tools_dir)}")
        return 0

    if missing:
        print(f"Missing: {', '.join(spec.key for spec in missing)}")
    if adb_missing:
        print("Missing: adb")
    if args.offline:
        print("Offline mode: nothing downloaded.")
        return 1

    result = ensure_tools(
        tools_dir, include_optional=args.all, log=print,
    )
    failed = failed_tools(result)
    for key, status in sorted(result.items()):
        print(f"  {key}: {status}")

    if adb_missing:
        ok = ensure_adb(tools_dir, log=print)
        print(f"  adb: {'ok' if ok else 'failed'}")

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
