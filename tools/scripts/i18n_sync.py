"""CLI for the translation catalog: check, sync, and add languages."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from core.i18n_sync import (  # noqa: E402
    I18N_DIR,
    SRC_DIR,
    add_language,
    sync_catalog,
    validate_catalog,
)


def _catalog_dir(value: str | None) -> Path:
    return Path(value).resolve() if value else I18N_DIR


def _cmd_check(args: argparse.Namespace) -> int:
    report = validate_catalog(
        i18n_dir=_catalog_dir(args.dir),
        src_dir=Path(args.src).resolve() if args.src else SRC_DIR,
        scan_code=not args.no_code,
    )
    if args.json:
        print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2))
        return 0 if report.ok else 1

    print(
        f"languages: {len(report.languages)}  keys: {report.key_count}"
    )
    for code in report.languages:
        percent = report.coverage.get(code)
        if percent is None:
            continue
        print(f"  {code:>3}  translated: {percent:6.2f}%")
    for message in report.errors:
        print(f"ERROR {message}")
    for message in report.warnings:
        print(f"WARN  {message}")
    if report.ok:
        print("OK")
        return 0
    print(f"FAILED ({len(report.errors)} errors)")
    return 1


def _cmd_sync(args: argparse.Namespace) -> int:
    changed = sync_catalog(
        i18n_dir=_catalog_dir(args.dir),
        langs=args.lang,
        keep_extra=args.keep_extra,
        dry_run=args.dry_run,
    )
    if not changed:
        print("nothing to sync")
        return 0
    prefix = "would sync" if args.dry_run else "synced"
    for code in changed:
        print(f"{prefix} {code}.json")
    return 0


def _cmd_add(args: argparse.Namespace) -> int:
    path = add_language(
        code=args.code,
        name=args.name,
        native_name=args.native,
        rtl=args.rtl,
        i18n_dir=_catalog_dir(args.dir),
    )
    print(f"added {path.name} and registered {args.code!r}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Check and sync Lucky Patcher PC translation catalogs.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="validate every locale against en")
    check.add_argument("--dir", help="translation directory")
    check.add_argument("--src", help="source directory for t() scanning")
    check.add_argument("--no-code", action="store_true", help="skip t() scan")
    check.add_argument("--json", action="store_true", help="JSON report")
    check.set_defaults(func=_cmd_check)

    sync = sub.add_parser("sync", help="fill/prune locales from en")
    sync.add_argument("--dir", help="translation directory")
    sync.add_argument(
        "--lang", action="append", help="limit to a language (repeatable)",
    )
    sync.add_argument(
        "--keep-extra", action="store_true", help="keep keys absent from en",
    )
    sync.add_argument(
        "--dry-run", action="store_true", help="report without writing",
    )
    sync.set_defaults(func=_cmd_sync)

    add = sub.add_parser("add", help="scaffold a new language from en")
    add.add_argument("code", help="language code, e.g. fr")
    add.add_argument("--name", required=True, help="English language name")
    add.add_argument("--native", required=True, help="native language name")
    add.add_argument("--rtl", action="store_true", help="right-to-left")
    add.add_argument("--dir", help="translation directory")
    add.set_defaults(func=_cmd_add)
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
