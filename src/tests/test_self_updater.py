"""Test core/self_updater.py — delta plan + apply, protected paths."""
from __future__ import annotations

import zipfile

import core.self_updater as su


def _make_zip(path, files: dict[str, bytes], top: str | None = None) -> None:
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            arc = f"{top}/{name}" if top else name
            z.writestr(arc, data)


def test_plan_detects_changed_added_unchanged(tmp_path):
    root = tmp_path / "app"
    (root / "src").mkdir(parents=True)
    (root / "src" / "same.py").write_bytes(b"SAME")
    (root / "src" / "changed.py").write_bytes(b"OLD")

    zip_path = tmp_path / "rel.zip"
    _make_zip(zip_path, {
        "src/same.py": b"SAME",
        "src/changed.py": b"NEW",
        "src/added.py": b"ADDED",
    })

    plan = su.plan_delta(str(zip_path), str(root))
    assert plan.changed == ["src/changed.py"]
    assert plan.added == ["src/added.py"]
    assert plan.unchanged == 1


def test_plan_strips_single_top_folder(tmp_path):
    root = tmp_path / "app"
    root.mkdir()
    (root / "a.py").write_bytes(b"OLD")

    zip_path = tmp_path / "rel.zip"
    _make_zip(
        zip_path, {"a.py": b"NEW", "b.py": b"B"},
        top="LuckyPatcher-PC-main",
    )

    plan = su.plan_delta(str(zip_path), str(root))
    assert "a.py" in plan.changed
    assert "b.py" in plan.added


def test_plan_does_not_strip_source_dir(tmp_path):
    """A legit top-level ``src/`` must NOT be treated as a wrapper."""
    root = tmp_path / "app"
    (root / "src").mkdir(parents=True)
    (root / "src" / "a.py").write_bytes(b"OLD")

    zip_path = tmp_path / "rel.zip"
    _make_zip(zip_path, {"src/a.py": b"NEW", "src/b.py": b"B"})

    plan = su.plan_delta(str(zip_path), str(root))
    assert plan.changed == ["src/a.py"]
    assert plan.added == ["src/b.py"]


def test_plan_preserves_protected_paths(tmp_path):
    root = tmp_path / "app"
    (root / "workspace").mkdir(parents=True)
    (root / "workspace" / "data.json").write_bytes(b"USER")
    (root / "tools" / "bin").mkdir(parents=True)
    (root / "tools" / "bin" / "apktool.jar").write_bytes(b"JAR")
    (root / "config").mkdir()
    (root / "config" / "default.yaml").write_bytes(b"user: config")

    zip_path = tmp_path / "rel.zip"
    _make_zip(zip_path, {
        "workspace/data.json": b"NEW",
        "tools/bin/apktool.jar": b"NEWJAR",
        "config/default.yaml": b"new: default",
        "app.py": b"NEWAPP",
    })

    plan = su.plan_delta(str(zip_path), str(root))
    assert "workspace/data.json" in plan.skipped
    assert "tools/bin/apktool.jar" in plan.skipped
    assert "config/default.yaml" in plan.skipped
    assert plan.added == ["app.py"]


def test_apply_writes_and_backs_up(tmp_path):
    root = tmp_path / "app"
    (root / "src").mkdir(parents=True)
    (root / "src" / "changed.py").write_bytes(b"OLD")
    (root / "src" / "same.py").write_bytes(b"SAME")

    zip_path = tmp_path / "rel.zip"
    _make_zip(zip_path, {
        "src/changed.py": b"NEW",
        "src/same.py": b"SAME",
        "src/added.py": b"ADDED",
    })
    plan = su.plan_delta(str(zip_path), str(root))
    backup = tmp_path / "backup"

    written = su.apply_delta(str(zip_path), str(root), plan, str(backup))
    assert set(written) == {"src/changed.py", "src/added.py"}
    assert (root / "src" / "changed.py").read_bytes() == b"NEW"
    assert (root / "src" / "added.py").read_bytes() == b"ADDED"
    # Unchanged file untouched; original backed up.
    assert (root / "src" / "same.py").read_bytes() == b"SAME"
    assert (backup / "src" / "changed.py").read_bytes() == b"OLD"


def test_self_update_dry_run_writes_nothing(tmp_path, monkeypatch):
    root = tmp_path / "app"
    root.mkdir()
    (root / "a.py").write_bytes(b"OLD")

    zip_path = tmp_path / "rel.zip"
    _make_zip(zip_path, {"a.py": b"NEW"})

    monkeypatch.setattr(su, "_DISABLE", False)
    monkeypatch.setattr(su, "find_latest_release", lambda **kw: su.SelfUpdateInfo(
        version="9.9.9", asset_url="http://x/y.zip", asset_name="y.zip",
    ))
    monkeypatch.setattr(su, "_http_get", lambda *a, **kw: zip_path.read_bytes())

    result = su.self_update(str(root), log_callback=lambda *_: None, dry_run=True)
    assert result.dry_run is True
    assert result.applied == []
    assert (root / "a.py").read_bytes() == b"OLD"  # untouched


def test_self_update_disabled(tmp_path, monkeypatch):
    monkeypatch.setattr(su, "_DISABLE", True)
    result = su.self_update(str(tmp_path), log_callback=lambda *_: None)
    assert result.version == ""
    assert result.applied == []


def test_is_protected():
    assert su._is_protected("workspace/x.json")
    assert su._is_protected("tools/bin/apktool.jar")
    assert su._is_protected("config/default.yaml")
    assert su._is_protected("src/mod.pyc")
    assert not su._is_protected("src/main.py")
    assert not su._is_protected("README.md")
