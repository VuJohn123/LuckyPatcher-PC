"""Data-level smoke tests for the i18n language registry.

GUI/RTL layout is verified in a GUI pass; these guard the catalog data itself:
the manifest is well-formed, every registered language has a file, the default
and fallback exist, and RTL languages are flagged correctly.
"""
from __future__ import annotations

import json
from pathlib import Path

I18N_DIR = Path(__file__).resolve().parents[2] / "assets" / "i18n"
MANIFEST = I18N_DIR / "languages.json"

# Languages that must be marked right-to-left when present.
_RTL_CODES = {"ar", "he", "ur", "fa"}


def _manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def test_default_and_fallback_present():
    data = _manifest()
    codes = {lang["code"] for lang in data["languages"]}
    assert data["default"] in codes
    assert data["fallback"] in codes


def test_every_language_has_a_file():
    data = _manifest()
    for lang in data["languages"]:
        path = I18N_DIR / f"{lang['code']}.json"
        assert path.exists(), f"missing catalog for {lang['code']}"


def test_rtl_languages_are_flagged():
    data = _manifest()
    by_code = {lang["code"]: lang for lang in data["languages"]}
    for code in _RTL_CODES & set(by_code):
        assert by_code[code].get("rtl") is True, f"{code} must be rtl:true"


def test_language_codes_are_unique():
    data = _manifest()
    codes = [lang["code"] for lang in data["languages"]]
    assert len(codes) == len(set(codes)), "duplicate language code"


def test_catalogs_are_valid_json_objects():
    for path in I18N_DIR.glob("*.json"):
        if path.name == "languages.json":
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        assert isinstance(data, dict), f"{path.name} root must be an object"
