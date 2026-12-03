"""Test core/settings_io.py — config export/import round-trip + validation."""
from __future__ import annotations

import json

from core import settings_io


def test_export_defaults_yaml(tmp_path):
    out = tmp_path / "cfg.yaml"
    ok, msg = settings_io.export_settings(str(out))
    assert ok is True
    assert out.exists()
    assert "auto_tune" in out.read_text(encoding="utf-8")


def test_export_json(tmp_path):
    out = tmp_path / "cfg.json"
    ok, _ = settings_io.export_settings(str(out))
    assert ok is True
    data = json.loads(out.read_text(encoding="utf-8"))
    assert "pipeline" in data


def test_export_explicit_config(tmp_path):
    out = tmp_path / "cfg.json"
    ok, _ = settings_io.export_settings(
        str(out), {"pipeline": {"apktool_jobs": 4}}
    )
    assert ok is True
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["pipeline"]["apktool_jobs"] == 4


def test_validate_unknown_section():
    warns = settings_io.validate_config({"nonexistent_section": {}})
    assert any("unknown section: nonexistent_section" in w for w in warns)


def test_validate_unknown_key():
    warns = settings_io.validate_config(
        {"pipeline": {"bogus_key": 1}}
    )
    assert any("unknown key: pipeline.bogus_key" in w for w in warns)


def test_validate_type_mismatch():
    # apktool_jobs default is "auto" (str); give an int where a dict-typed
    # default is expected instead -> use a known non-dict mismatch.
    warns = settings_io.validate_config(
        {"signing": {"key_type": 123}}
    )
    assert any("signing.key_type" in w for w in warns)


def test_validate_clean_config():
    # A minimal valid subset of the real defaults -> no warnings.
    warns = settings_io.validate_config(
        {"pipeline": {"apktool_jobs": "auto"}}
    )
    assert warns == []


def test_import_roundtrip(tmp_path, monkeypatch):
    src = tmp_path / "in.json"
    settings_io.export_settings(str(src), {"pipeline": {"apktool_jobs": 8}})

    dst = tmp_path / "config" / "default.yaml"
    monkeypatch.setattr(settings_io, "config_path", lambda: dst)
    ok, msg, warns = settings_io.import_settings(str(src))
    assert ok is True
    assert dst.exists()
    # Backup of any pre-existing file: none existed, so no .bak required.
    assert "pipeline" in dst.read_text(encoding="utf-8")


def test_import_backs_up_existing(tmp_path, monkeypatch):
    dst = tmp_path / "config" / "default.yaml"
    dst.parent.mkdir(parents=True)
    dst.write_text("pipeline:\n  apktool_jobs: 2\n", encoding="utf-8")
    monkeypatch.setattr(settings_io, "config_path", lambda: dst)

    src = tmp_path / "in.json"
    settings_io.export_settings(str(src), {"pipeline": {"apktool_jobs": 9}})
    ok, _, _ = settings_io.import_settings(str(src))
    assert ok is True
    bak = dst.with_suffix(".yaml.bak")
    assert bak.exists()
    assert "apktool_jobs: 2" in bak.read_text(encoding="utf-8")


def test_import_missing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings_io, "config_path", lambda: tmp_path / "default.yaml"
    )
    ok, msg, warns = settings_io.import_settings(str(tmp_path / "nope.json"))
    assert ok is False
    assert warns == []
    assert "read failed" in msg


def test_import_non_mapping(tmp_path, monkeypatch):
    bad = tmp_path / "bad.json"
    bad.write_text("[1, 2, 3]", encoding="utf-8")
    monkeypatch.setattr(
        settings_io, "config_path", lambda: tmp_path / "default.yaml"
    )
    ok, msg, _ = settings_io.import_settings(str(bad))
    assert ok is False
    assert "mapping" in msg


# --------------------------------------------------------------------------- #
# In-app config editing (read_active_config / save / update)
# --------------------------------------------------------------------------- #
def test_read_active_config_has_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr(
        settings_io, "config_path", lambda: tmp_path / "missing.yaml"
    )
    cfg = settings_io.read_active_config()
    # Falls back to built-in defaults when the file is absent.
    assert cfg["ui"]["font_size"] == settings_io._DEFAULTS["ui"]["font_size"]
    assert "pipeline" in cfg


def test_update_config_values_persists(tmp_path, monkeypatch):
    dst = tmp_path / "config" / "default.yaml"
    monkeypatch.setattr(settings_io, "config_path", lambda: dst)

    ok, msg, warns = settings_io.update_config_values(
        {"ui": {"font_size": 17}}
    )
    assert ok is True
    assert dst.exists()
    # Re-read reflects the change and keeps other ui keys.
    cfg = settings_io.read_active_config()
    assert cfg["ui"]["font_size"] == 17
    assert "theme" in cfg["ui"]


def test_update_config_values_backs_up(tmp_path, monkeypatch):
    dst = tmp_path / "config" / "default.yaml"
    dst.parent.mkdir(parents=True)
    dst.write_text("ui:\n  font_size: 13\n", encoding="utf-8")
    monkeypatch.setattr(settings_io, "config_path", lambda: dst)

    ok, _, _ = settings_io.update_config_values({"ui": {"font_size": 20}})
    assert ok is True
    bak = dst.with_suffix(".yaml.bak")
    assert bak.exists()
    assert "font_size: 13" in bak.read_text(encoding="utf-8")


def test_deep_merge_copy_does_not_mutate():
    base = {"ui": {"font_size": 13, "theme": "dark"}}
    merged = settings_io._deep_merge_copy(base, {"ui": {"font_size": 16}})
    assert merged["ui"]["font_size"] == 16
    assert merged["ui"]["theme"] == "dark"
    # Original untouched.
    assert base["ui"]["font_size"] == 13
