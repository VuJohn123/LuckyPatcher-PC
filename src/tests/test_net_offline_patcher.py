"""Test NetOfflinePatcher — boolean network checks forced false (app-wide)."""
import os
import tempfile

from patcher.net_offline_patcher import NetOfflinePatcher


def _patch(tmp: str, rel: str, content: str, **kw):
    p = os.path.join(tmp, "smali", *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(content)
    n = NetOfflinePatcher(tmp, log_callback=lambda *_: None, **kw).patch()
    with open(p, encoding="utf-8") as f:
        return n, f.read()


def _bool_method(name: str) -> str:
    return (
        f".method public {name}()Z\n"
        "    .locals 1\n"
        "    invoke-static {}, Landroid/net/ConnectivityManager;->activeNetworkInfo()Z\n"
        "    move-result v0\n"
        "    return v0\n"
        ".end method\n"
    )


def _int_method(name: str) -> str:
    return (
        f".method public {name}()I\n"
        "    .locals 1\n"
        "    const/4 v0, 0x1\n"
        "    return v0\n"
        ".end method\n"
    )


def test_bool_network_check_returns_false():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "com/example/Net.smali", _bool_method("isOnline")
        )
        assert n >= 1
        assert "const/4 v0, 0x0" in content
        assert "move-result" not in content


def test_int_helper_untouched():
    # isOnline returning int must NOT be rewritten (ret filter "Z").
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "com/example/Net.smali", _int_method("isOnline")
        )
        assert n == 0
        assert "const/4 v0, 0x1" in content


def test_multiple_methods():
    with tempfile.TemporaryDirectory() as tmp:
        body = (
            _bool_method("isOnline")
            + _bool_method("isNetworkAvailable")
            + _bool_method("hasInternetConnection")
        )
        n, content = _patch(tmp, "com/example/Net.smali", body)
        # patch_files counts files (one), all three neutralized within it.
        assert n == 1
        assert "move-result" not in content
        assert content.count("const/4 v0, 0x0") == 3


def test_idempotent():
    with tempfile.TemporaryDirectory() as tmp:
        rel = "com/example/Net.smali"
        _w = os.path.join(tmp, "smali", *rel.split("/"))
        os.makedirs(os.path.dirname(_w), exist_ok=True)
        with open(_w, "w", encoding="utf-8") as f:
            f.write(_bool_method("isOnline"))
        p = NetOfflinePatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 1
        assert p.patch() == 0


def test_abstract_method_skipped():
    with tempfile.TemporaryDirectory() as tmp:
        content = (
            ".method public abstract isOnline()Z\n"
            ".end method\n"
        )
        n, out = _patch(tmp, "com/example/Net.smali", content)
        assert n == 0
        assert "abstract" in out
