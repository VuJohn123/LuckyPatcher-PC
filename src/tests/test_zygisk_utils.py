"""Test patcher/zygisk_utils.py."""
import os
import zipfile

from patcher.zygisk_utils import create_zygisk_module


def test_create_module_basic(tmp_path):
    out = str(tmp_path / "module.zip")
    result = create_zygisk_module(out)
    assert result == out
    assert os.path.exists(out)


def test_module_structure(tmp_path):
    out = str(tmp_path / "module.zip")
    create_zygisk_module(out)
    with zipfile.ZipFile(out, "r") as z:
        names = z.namelist()
    assert "module.prop" in names
    assert "post-fs-data.sh" in names
    assert "zygisk/api.txt" in names


def test_module_prop_id(tmp_path):
    out = str(tmp_path / "module.zip")
    create_zygisk_module(out)
    with zipfile.ZipFile(out, "r") as z:
        prop = z.read("module.prop").decode()
    assert "id=lp_pc_zygisk_patch" in prop
    assert "Zygisk" in prop


def test_old_new_differ(tmp_path):
    new_zip = str(tmp_path / "new.zip")
    old_zip = str(tmp_path / "old.zip")
    create_zygisk_module(new_zip, version="new")
    create_zygisk_module(old_zip, version="old")
    with zipfile.ZipFile(new_zip, "r") as z:
        new_prop = z.read("module.prop").decode()
        new_api = z.read("zygisk/api.txt").decode()
    with zipfile.ZipFile(old_zip, "r") as z:
        old_prop = z.read("module.prop").decode()
        old_api = z.read("zygisk/api.txt").decode()
    assert new_prop != old_prop
    assert new_api.strip() == "2"
    assert old_api.strip() == "1"


def test_with_services_jar(tmp_path):
    jar = tmp_path / "services.jar"
    jar.write_bytes(b"fake-jar")
    out = str(tmp_path / "module.zip")
    create_zygisk_module(out, services_jar_path=str(jar))
    with zipfile.ZipFile(out, "r") as z:
        names = z.namelist()
    assert "zygisk/services.jar" in names


def test_missing_jar_tolerated(tmp_path):
    out = str(tmp_path / "module.zip")
    result = create_zygisk_module(out, services_jar_path="/nonexistent.jar")
    assert result == out
    assert os.path.getsize(out) > 0
