"""Test i18n language persistence + SUPPORTED_LANGUAGES constant."""
from __future__ import annotations

import json

from core import i18n


class TestSupportedLanguages:
    def test_constant_is_canonical(self):
        assert i18n.SUPPORTED_LANGUAGES == (
            "vi", "en", "zh", "ru", "es", "pt", "tr", "id",
        )

    def test_available_languages_matches_files(self):
        langs = i18n.available_languages()
        # Every canonical language has a JSON file.
        for code in i18n.SUPPORTED_LANGUAGES:
            assert code in langs


class TestPersistence:
    def test_set_language_writes_prefs(self, tmp_path, monkeypatch):
        # Persistence is inert under pytest; test the helpers directly.
        prefs = tmp_path / "language.json"
        monkeypatch.setattr(i18n, "_PREFS_PATH", prefs)
        monkeypatch.setattr(i18n, "_UNDER_PYTEST", False)
        i18n._write_persisted_lang("ru")
        assert prefs.exists()
        assert json.loads(prefs.read_text(encoding="utf-8"))["language"] == "ru"
        assert i18n._read_persisted_lang() == "ru"

    def test_read_persisted_invalid_returns_none(self, tmp_path, monkeypatch):
        prefs = tmp_path / "language.json"
        prefs.write_text(json.dumps({"language": "xx"}), encoding="utf-8")
        monkeypatch.setattr(i18n, "_PREFS_PATH", prefs)
        monkeypatch.setattr(i18n, "_UNDER_PYTEST", False)
        assert i18n._read_persisted_lang() is None

    def test_read_persisted_missing_file(self, tmp_path, monkeypatch):
        monkeypatch.setattr(i18n, "_PREFS_PATH", tmp_path / "nope.json")
        monkeypatch.setattr(i18n, "_UNDER_PYTEST", False)
        assert i18n._read_persisted_lang() is None

    def test_write_is_inert_under_pytest(self, tmp_path, monkeypatch):
        prefs = tmp_path / "language.json"
        monkeypatch.setattr(i18n, "_PREFS_PATH", prefs)
        monkeypatch.setattr(i18n, "_UNDER_PYTEST", True)
        i18n._write_persisted_lang("vi")
        assert not prefs.exists()
