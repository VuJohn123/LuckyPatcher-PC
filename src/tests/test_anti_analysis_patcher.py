"""Test AntiAnalysisPatcher — root/emulator/Frida detectors return false."""
import os
import tempfile

from patcher.anti_analysis_patcher import AntiAnalysisPatcher


def _patch(tmp: str, rel: str, content: str, **kw):
    p = os.path.join(tmp, "smali", *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(content)
    n = AntiAnalysisPatcher(tmp, log_callback=lambda *_: None, **kw).patch()
    with open(p, encoding="utf-8") as f:
        return n, f.read()


def _bool_method(name: str) -> str:
    return (
        f".method public {name}()Z\n"
        "    .locals 1\n"
        "    invoke-static {}, Lx;->check()Z\n"
        "    move-result v0\n"
        "    return v0\n"
        ".end method\n"
    )


def test_root_returns_false():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(tmp, "com/example/Root.smali", _bool_method("isRooted"))
        assert n >= 1
        assert "const/4 v0, 0x0" in content
        assert "invoke-static" not in content


def test_emulator_returns_false():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(tmp, "com/example/Emu.smali", _bool_method("isEmulator"))
        assert n >= 1
        assert "return v0" in content


def test_frida_returns_false():
    with tempfile.TemporaryDirectory() as tmp:
        n, _ = _patch(tmp, "com/example/F.smali", _bool_method("detectFrida"))
        assert n >= 1


def test_subtoggle_disables_root():
    with tempfile.TemporaryDirectory() as tmp:
        n, _ = _patch(
            tmp, "com/example/Root.smali", _bool_method("isRooted"),
            root=False,
        )
        assert n == 0


def test_idempotent():
    with tempfile.TemporaryDirectory() as tmp:
        rel = "com/example/Root.smali"
        _w = os.path.join(tmp, "smali", *rel.split("/"))
        os.makedirs(os.path.dirname(_w), exist_ok=True)
        with open(_w, "w", encoding="utf-8") as f:
            f.write(_bool_method("isRooted"))
        p = AntiAnalysisPatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 1
        assert p.patch() == 0


def test_rootbeer_busybox_method():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "com/scottyab/rootbeer/RootBeeG.smali",
            _bool_method("isRootedWithBusyBoxCheck"),
        )
        assert n >= 1
        assert "const/4 v0, 0x0" in content


def test_rootbeer_magisk_and_rwpaths():
    with tempfile.TemporaryDirectory() as tmp:
        n, _ = _patch(
            tmp, "com/scottyab/rootbeer/RootBeeG.smali",
            _bool_method("checkForMagiskBinary") + _bool_method("checkForRWPaths"),
        )
        assert n >= 1


def test_emulator_subtoggle_disables():
    with tempfile.TemporaryDirectory() as tmp:
        n, _ = _patch(
            tmp, "com/example/Emu.smali", _bool_method("isEmulator"),
            emulator=False,
        )
        assert n == 0


def test_frida_subtoggle_disables():
    with tempfile.TemporaryDirectory() as tmp:
        n, _ = _patch(
            tmp, "com/example/F.smali", _bool_method("detectFrida"),
            frida=False,
        )
        assert n == 0


def test_check_for_dangerous_props():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "com/example/Root.smali", _bool_method("checkForDangerousProps"),
        )
        assert n >= 1
        assert "invoke-static" not in content


def test_cloner_virtualapp_returns_false():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "com/example/VirtualApp.smali", _bool_method("isVirtualApp"),
        )
        assert n >= 1
        assert "const/4 v0, 0x0" in content


def test_cloner_parallel_space_returns_false():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "com/example/Clone.smali",
            _bool_method("isParallelSpace") + _bool_method("isCloneApp"),
        )
        # One file patched; both detector methods neutralized within it.
        assert n == 1
        assert content.count("const/4 v0, 0x0") == 2


def test_cloner_subtoggle_disables():
    with tempfile.TemporaryDirectory() as tmp:
        n, _ = _patch(
            tmp, "com/example/VirtualApp.smali", _bool_method("isVirtualApp"),
            cloner=False,
        )
        assert n == 0


def test_magisk_zygisk_detectors():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "com/example/Root.smali",
            _bool_method("detectMagisk") + _bool_method("checkForZygisk"),
        )
        assert n == 1
        assert content.count("const/4 v0, 0x0") == 2


def test_ptrace_tracerpid_detectors():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "com/example/Anti.smali",
            _bool_method("detectTracerPid") + _bool_method("checkPtrace"),
        )
        assert n == 1
        assert content.count("const/4 v0, 0x0") == 2
