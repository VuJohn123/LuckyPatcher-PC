"""Test ForceUpdatePatcher — version gates report up-to-date."""
import os
import tempfile

from patcher.force_update_patcher import ForceUpdatePatcher


def _patch(tmp: str, content: str):
    p = os.path.join(tmp, "smali", "com", "example", "Upd.smali")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(content)
    n = ForceUpdatePatcher(tmp, log_callback=lambda *_: None).patch()
    with open(p, encoding="utf-8") as f:
        return n, f.read()


def test_is_update_required_false():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(tmp,
            ".class public Lcom/example/Upd;\n"
            ".method public isUpdateRequired()Z\n"
            "    .locals 1\n    invoke-static {}, Lx;->v()Z\n    move-result v0\n    return v0\n.end method\n",
        )
        assert n >= 1
        assert "const/4 v0, 0x0" in content


def test_check_for_update_void():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(tmp,
            ".class public Lcom/example/Upd;\n"
            ".method public checkForUpdate()V\n"
            "    .locals 1\n    invoke-virtual {}, Lx;->go()V\n    return-void\n.end method\n",
        )
        assert n >= 1
        assert "invoke-virtual" not in content


def test_compare_versions_int():
    with tempfile.TemporaryDirectory() as tmp:
        n, _ = _patch(tmp,
            ".class public Lcom/example/Upd;\n"
            ".method public compareVersions(Ljava/lang/String;Ljava/lang/String;)I\n"
            "    .locals 2\n    const/4 v0, 0x1\n    return v0\n.end method\n",
        )
        assert n >= 1


def test_unrelated_untouched():
    with tempfile.TemporaryDirectory() as tmp:
        original = (
            ".class public Lcom/example/App;\n"
            ".method public build()V\n    .locals 0\n    return-void\n.end method\n"
        )
        n, content = _patch(tmp, original)
        assert n == 0
        assert content == original


def test_play_in_app_update_check_for_update():
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(
            tmp, "smali", "com", "google", "android", "play", "core",
            "appupdate", "AppUpdateInfo.smali",
        )
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(
                ".class public Lcom/google/android/play/core/appupdate/AppUpdateInfo;\n"
                ".method public isUpdateAvailable()Z\n"
                "    .locals 1\n    invoke-static {}, Lx;->v()Z\n    move-result v0\n    return v0\n.end method\n"
            )
        n = ForceUpdatePatcher(tmp, log_callback=lambda *_: None).patch()
        with open(p, encoding="utf-8") as f:
            content = f.read()
        assert n >= 1
        assert "const/4 v0, 0x0" in content


def test_is_outdated_false():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(tmp,
            ".class public Lcom/example/Upd;\n"
            ".method public isOutdated()Z\n"
            "    .locals 1\n    invoke-static {}, Lx;->v()Z\n    move-result v0\n    return v0\n.end method\n",
        )
        assert n >= 1
        assert "const/4 v0, 0x0" in content
