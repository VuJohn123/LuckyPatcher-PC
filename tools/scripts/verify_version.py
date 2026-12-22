"""Verify all version artifacts match the single source of truth.

Single source of truth: ``src/core/version.py`` (``VERSION``).

Hard-checked (exit 1 on mismatch):
  * ``pyproject.toml``  -> [project].version
  * ``version.json``    -> ``version``
  * every ``assets/i18n/*.json`` -> ``sidebar.version`` (leading ``v`` stripped)

Reported only (not fatal):
  * ``src/mcp/__init__.py`` fallback ``__version__`` literal

Usage:
    python tools/scripts/verify_version.py
"""
from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERSION_FILE = ROOT / "src" / "core" / "version.py"
PY_PROJECT = ROOT / "pyproject.toml"
VERSION_JSON = ROOT / "version.json"
I18N_DIR = ROOT / "assets" / "i18n"

ISSUES: list[str] = []


def _fail(msg: str) -> None:
    ISSUES.append(msg)
    print(f"  [MISMATCH] {msg}")


def _ok(msg: str) -> None:
    print(f"  [OK] {msg}")


def _source_version() -> str:
    text = VERSION_FILE.read_text(encoding="utf-8")
    m = re.search(r'^VERSION\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if not m:
        raise RuntimeError(f"Cannot find VERSION in {VERSION_FILE}")
    return m.group(1)


def main() -> int:
    ver = _source_version()
    tag_ver = f"v{ver}"
    print(f"Single source of truth ({VERSION_FILE.relative_to(ROOT)}): {ver}")

    # --- pyproject.toml ---
    data = tomllib.loads(PY_PROJECT.read_text(encoding="utf-8"))
    proj_ver = data["project"]["version"]
    if proj_ver != ver:
        _fail(f"pyproject.toml version={proj_ver} != source {ver}")
    else:
        _ok(f"pyproject.toml version={proj_ver}")

    # --- version.json ---
    vj = json.loads(VERSION_JSON.read_text(encoding="utf-8"))
    vj_ver = vj["version"]
    if vj_ver != ver:
        _fail(f"version.json version={vj_ver} != source {ver}")
    else:
        _ok(f"version.json version={vj_ver}")

    # --- i18n sidebar.version (all locales) ---
    # languages.json is a locale registry (default/fallback/languages keys),
    # not a translation file — it legitimately lacks sidebar.version.
    locale_files = [p for p in sorted(I18N_DIR.glob("*.json")) if p.name != "languages.json"]
    i18n_ok = True
    for path in locale_files:
        data = json.loads(path.read_text(encoding="utf-8"))
        try:
            sidebar_ver = data["sidebar"]["version"]
        except KeyError:
            _fail(f"{path.name}: missing sidebar.version key")
            i18n_ok = False
            continue
        if sidebar_ver != tag_ver:
            _fail(f"{path.name} sidebar.version={sidebar_ver} != expected {tag_ver}")
            i18n_ok = False
        else:
            print(f"  [OK] {path.name} sidebar.version={sidebar_ver}")
    if i18n_ok:
        _ok(f"all {len(locale_files)} i18n locales sidebar.version={tag_ver}")

    # --- mcp/__init__.py fallback (reported only) ---
    mcp_file = ROOT / "src" / "mcp" / "__init__.py"
    mcp_text = mcp_file.read_text(encoding="utf-8")
    m = re.search(r'__version__\s*=\s*"([^"]+)"', mcp_text)
    if m and m.group(1) != ver:
        print(f"  [NOTE] src/mcp/__init__.py fallback __version__={m.group(1)} != source {ver} "
              "(only used on import failure; update for consistency)")
    else:
        print(f"  [OK] src/mcp/__init__.py fallback __version__={m.group(1) if m else '<none>'}")

    print()
    if ISSUES:
        print(f"VERSION DRIFT DETECTED: {len(ISSUES)} issue(s)")
        for issue in ISSUES:
            print(f"  - {issue}")
        return 1
    print("VERSION CONSISTENT across all artifacts.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
