"""Tests for translation catalog validation and sync tooling."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.i18n import SUPPORTED_LANGUAGES
from core.i18n_sync import (
    BASE_LANG,
    I18N_DIR,
    add_language,
    flatten,
    html_tags,
    load_json,
    load_manifest,
    placeholders,
    scan_source_keys,
    sync_catalog,
    validate_catalog,
    write_json,
)

BASE = {
    "main": {
        "title": "<b>Title</b>",
        "loaded": "{count} apps from {path}",
    },
}


def _make_catalog(
    tmp_path: Path,
    code: str = "xx",
    locale: dict | None = None,
) -> Path:
    i18n_dir = tmp_path / "i18n"
    i18n_dir.mkdir()
    write_json(i18n_dir / "en.json", BASE)
    languages = [{
        "code": "en",
        "name": "English",
        "native_name": "English",
        "rtl": False,
    }]
    if locale is not None:
        write_json(i18n_dir / f"{code}.json", locale)
        languages.append({
            "code": code,
            "name": "Test",
            "native_name": "Test",
            "rtl": False,
        })
    write_json(
        i18n_dir / "languages.json",
        {"default": "en", "fallback": "en", "languages": languages},
    )
    return i18n_dir


def _validate(i18n_dir: Path, tmp_path: Path):
    return validate_catalog(
        i18n_dir=i18n_dir,
        src_dir=tmp_path / "src",
        scan_code=False,
    )


# ============================================================
# Repo catalog
# ============================================================
class TestRepoCatalog:
    def test_report_is_clean(self):
        report = validate_catalog()
        assert report.ok, report.errors[:20]
        base = flatten(load_json(I18N_DIR / f"{BASE_LANG}.json"))
        assert report.key_count == len(base)
        assert tuple(report.languages) == SUPPORTED_LANGUAGES
        assert report.coverage["en"] == 100.0

    def test_all_locales_have_same_keys(self):
        manifest = load_manifest()
        base = set(flatten(load_json(I18N_DIR / f"{BASE_LANG}.json")))
        for language in manifest.languages:
            data = load_json(I18N_DIR / f"{language.code}.json")
            assert set(flatten(data)) == base, language.code

    def test_manifest_matches_files(self):
        manifest = load_manifest()
        files = {
            path.stem for path in I18N_DIR.glob("*.json")
        } - {"languages"}
        assert set(manifest.codes) == files
        assert manifest.default == "en"
        assert manifest.fallback == "en"


# ============================================================
# Helpers
# ============================================================
class TestHelpers:
    def test_placeholders(self):
        assert placeholders("{count} apps from {path}") == [
            "count", "path",
        ]
        assert placeholders("no fields") == []

    def test_placeholders_invalid_braces(self):
        with pytest.raises(ValueError):
            placeholders("broken {field")

    def test_html_tags(self):
        assert html_tags("<b>Title</b><br>") == [
            (False, "b"), (True, "b"), (False, "br"),
        ]

    def test_flatten(self):
        assert flatten({"a": {"b": "c"}, "d": "e"}) == {
            "a.b": "c", "d": "e",
        }

    def test_duplicate_key_rejected(self, tmp_path):
        path = tmp_path / "dup.json"
        path.write_text('{"a": 1, "a": 2}', encoding="utf-8")
        with pytest.raises(ValueError, match="duplicate key"):
            load_json(path)


# ============================================================
# Validation
# ============================================================
class TestValidation:
    def test_missing_key(self, tmp_path):
        i18n_dir = _make_catalog(tmp_path, locale={
            "main": {"title": "<b>Titre</b>"},
        })
        report = _validate(i18n_dir, tmp_path)
        assert not report.ok
        assert any("missing key main.loaded" in e for e in report.errors)

    def test_extra_key(self, tmp_path):
        i18n_dir = _make_catalog(tmp_path, locale={
            "main": {
                "title": "<b>Titre</b>",
                "loaded": "{count} apps from {path}",
                "old": "orphan",
            },
        })
        report = _validate(i18n_dir, tmp_path)
        assert not report.ok
        assert any("extra key main.old" in e for e in report.errors)

    def test_placeholder_mismatch(self, tmp_path):
        i18n_dir = _make_catalog(tmp_path, locale={
            "main": {
                "title": "<b>Titre</b>",
                "loaded": "{total} apps",
            },
        })
        report = _validate(i18n_dir, tmp_path)
        assert any("placeholders" in e for e in report.errors)

    def test_html_mismatch(self, tmp_path):
        i18n_dir = _make_catalog(tmp_path, locale={
            "main": {
                "title": "Titre",
                "loaded": "{count} apps from {path}",
            },
        })
        report = _validate(i18n_dir, tmp_path)
        assert any("HTML tags differ" in e for e in report.errors)

    def test_empty_value(self, tmp_path):
        i18n_dir = _make_catalog(tmp_path, locale={
            "main": {
                "title": "<b>Titre</b>",
                "loaded": "   ",
            },
        })
        report = _validate(i18n_dir, tmp_path)
        assert any("main.loaded is empty" in e for e in report.errors)

    def test_unregistered_file(self, tmp_path):
        i18n_dir = _make_catalog(tmp_path, locale={
            "main": {
                "title": "<b>Titre</b>",
                "loaded": "{count} apps from {path}",
            },
        })
        write_json(i18n_dir / "yy.json", BASE)
        report = _validate(i18n_dir, tmp_path)
        assert any("not registered" in e for e in report.errors)

    def test_missing_file(self, tmp_path):
        i18n_dir = _make_catalog(tmp_path, locale={
            "main": {
                "title": "<b>Titre</b>",
                "loaded": "{count} apps from {path}",
            },
        })
        (i18n_dir / "xx.json").unlink()
        report = _validate(i18n_dir, tmp_path)
        assert any("missing translation file" in e for e in report.errors)


# ============================================================
# Sync
# ============================================================
class TestSync:
    def test_adds_missing_and_prunes_extra(self, tmp_path):
        i18n_dir = _make_catalog(tmp_path, locale={
            "main": {"title": "<b>Titre</b>", "old": "orphan"},
        })
        changed = sync_catalog(i18n_dir=i18n_dir)
        assert changed == ["xx"]
        data = load_json(i18n_dir / "xx.json")
        assert data == {
            "main": {
                "title": "<b>Titre</b>",
                "loaded": "{count} apps from {path}",
            },
        }

    def test_keep_extra(self, tmp_path):
        i18n_dir = _make_catalog(tmp_path, locale={
            "main": {"title": "<b>Titre</b>", "old": "orphan"},
        })
        sync_catalog(i18n_dir=i18n_dir, keep_extra=True)
        data = load_json(i18n_dir / "xx.json")
        assert data["main"]["old"] == "orphan"

    def test_dry_run_does_not_write(self, tmp_path):
        i18n_dir = _make_catalog(tmp_path, locale={
            "main": {"title": "<b>Titre</b>"},
        })
        before = (i18n_dir / "xx.json").read_text(encoding="utf-8")
        sync_catalog(i18n_dir=i18n_dir, dry_run=True)
        assert (i18n_dir / "xx.json").read_text(encoding="utf-8") == before

    def test_unknown_language(self, tmp_path):
        i18n_dir = _make_catalog(tmp_path, locale={
            "main": {
                "title": "<b>Titre</b>",
                "loaded": "{count} apps from {path}",
            },
        })
        with pytest.raises(ValueError, match="Unknown language"):
            sync_catalog(i18n_dir=i18n_dir, langs=["zz"])


# ============================================================
# Add language
# ============================================================
class TestAddLanguage:
    def test_scaffolds_file_and_manifest(self, tmp_path):
        i18n_dir = _make_catalog(tmp_path)
        path = add_language(
            "fr", "French", "Français", i18n_dir=i18n_dir,
        )
        assert path == i18n_dir / "fr.json"
        assert load_json(path) == BASE
        manifest = load_manifest(i18n_dir)
        assert manifest.codes == ("en", "fr")
        assert manifest.languages[1].native_name == "Français"

    def test_rejects_duplicate(self, tmp_path):
        i18n_dir = _make_catalog(tmp_path)
        add_language("fr", "French", "Français", i18n_dir=i18n_dir)
        with pytest.raises(ValueError, match="already registered"):
            add_language("fr", "French", "Français", i18n_dir=i18n_dir)

    def test_rejects_invalid_code(self, tmp_path):
        i18n_dir = _make_catalog(tmp_path)
        with pytest.raises(ValueError, match="Invalid language code"):
            add_language("FR!", "French", "Français", i18n_dir=i18n_dir)


# ============================================================
# Source scanning
# ============================================================
class TestSourceScan:
    def test_finds_literal_and_dynamic_keys(self, tmp_path):
        src = tmp_path / "src"
        src.mkdir()
        (src / "sample.py").write_text(
            "from core.i18n import t\n"
            "t('main.title')\n"
            "t(f'dialog.resign.key.{name}')\n",
            encoding="utf-8",
        )
        literal, prefixes = scan_source_keys(src)
        assert literal == {"main.title"}
        assert prefixes == {"dialog.resign.key."}

    def test_skips_tests_and_invalid_files(self, tmp_path):
        src = tmp_path / "src"
        tests = src / "tests"
        tests.mkdir(parents=True)
        (tests / "test_x.py").write_text("t('ignored')", encoding="utf-8")
        (src / "broken.py").write_text("def (", encoding="utf-8")
        assert scan_source_keys(src) == (set(), set())

    def test_json_roundtrip(self, tmp_path):
        path = tmp_path / "x.json"
        write_json(path, {"a": "b"})
        assert json.loads(path.read_text(encoding="utf-8")) == {"a": "b"}
        assert path.read_text(encoding="utf-8").endswith("\n")
