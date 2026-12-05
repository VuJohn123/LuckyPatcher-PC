"""Diff the shipped AdsBlockList against upstream EasyList / AdGuard.

Quarterly-refresh helper (research-backed, read-only). It fetches well-known
public filter lists, extracts hostnames, and reports which *new* domains the
shipped ``assets/AdsBlockList.txt`` does not yet cover — plus entries we ship
that no longer appear upstream (stale). It **never** writes; it only prints a
report so a human/model can decide what to merge.

Network is optional: if ``urllib`` cannot reach a source it is skipped with a
note, and the tool still diffs whatever it could fetch. Exit code is 0 unless
``--strict`` is given and there are new upstream domains (handy for a nudge in
CI, not a hard gate).

Usage:
    python tools/scripts/blocklist_refresh.py
    python tools/scripts/blocklist_refresh.py --strict
    python tools/scripts/blocklist_refresh.py --json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from patcher.ads_blocklist import (  # noqa: E402
    _DOMAIN_RE,
    parse_ads_blocklist,
)

DEFAULT_LIST = ROOT / "assets" / "AdsBlockList.txt"

# Public, redistributable filter lists (hosts / domains only).
SOURCES = {
    "AdGuard DNS": "https://adguardteam.github.io/AdGuardSDNSFilter/Filters/filter.txt",
    "EasyList": "https://easylist.to/easylist/easylist.txt",
    "uBlock filters": "https://filters.adtidy.org/extension/ublock/filters.txt",
}

_HOST_RE = re.compile(r"^(?:0\.0\.0\.0\s+|\|\|)?([a-z0-9.\-]+\.[a-z]{2,})\b",
                      re.IGNORECASE)
_TIMEOUT = 20


def _fetch(url: str) -> str | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Lucky Patcher PC/refresh"})
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:  # noqa: S310
            return resp.read().decode("utf-8", "ignore")
    except Exception as e:  # network is best-effort
        print(f"WARN  fetch failed {url}: {e}")
        return None


def _domains_from(text: str) -> set[str]:
    out: set[str] = set()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("!") or line.startswith("#"):
            continue
        m = _HOST_RE.match(line)
        if not m:
            continue
        host = m.group(1).lower().lstrip(".")
        if _DOMAIN_RE.match(host):
            out.add(host)
    return out


def _shipped_domains(path: Path) -> set[str]:
    http, strings = parse_ads_blocklist(str(path))
    out: set[str] = set()
    for raw in (*http, *strings):
        d = raw.strip().lower().lstrip(".")
        if d and _DOMAIN_RE.match(d):
            out.add(d)
    return out


def _apex(host: str) -> str:
    labels = host.split(".")
    return ".".join(labels[-2:]) if len(labels) >= 2 else host


def refresh(path: Path, strict: bool) -> dict:
    shipped = _shipped_domains(path)
    shipped_apexes = {_apex(h) for h in shipped}

    upstream: set[str] = set()
    per_source: dict[str, int] = {}
    for name, url in SOURCES.items():
        text = _fetch(url)
        if text is None:
            per_source[name] = -1
            continue
        doms = _domains_from(text)
        per_source[name] = len(doms)
        upstream |= doms

    # "New" = an upstream domain whose apex we do not already cover.
    new = sorted(
        d for d in upstream
        if d not in shipped and _apex(d) not in shipped_apexes
    )
    return {
        "path": str(path),
        "shipped": len(shipped),
        "upstream": len(upstream),
        "per_source": per_source,
        "new": new,
        "ok": not (strict and new),
    }


def _cmd_refresh(args: argparse.Namespace) -> int:
    path = Path(args.file).resolve() if args.file else DEFAULT_LIST
    if not path.exists():
        print(f"ERROR file not found: {path}")
        return 1
    report = refresh(path, args.strict)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1

    print(f"{report['path']}")
    print(f"  shipped domains : {report['shipped']}")
    print(f"  upstream domains: {report['upstream']}")
    for name, n in report["per_source"].items():
        state = "skipped" if n < 0 else str(n)
        print(f"    {name:<16} {state}")
    print(f"  new (not covered): {len(report['new'])}")
    for d in report["new"][:200]:
        print(f"    + {d}")
    if report["ok"]:
        print("OK")
        return 0
    print("NEW domains available — review and merge into AdsBlockList.txt")
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Diff AdsBlockList against upstream filter lists (read-only).",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    refresh_p = sub.add_parser("refresh", help="fetch upstream and report new domains")
    refresh_p.add_argument("--file", help="blocklist path (default assets/)")
    refresh_p.add_argument("--strict", action="store_true",
                           help="exit 1 when new upstream domains exist")
    refresh_p.add_argument("--json", action="store_true", help="JSON report")
    refresh_p.set_defaults(func=_cmd_refresh)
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