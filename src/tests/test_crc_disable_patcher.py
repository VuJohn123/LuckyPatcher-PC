"""Test CRCDisablePatcher — boolean CRC/checksum checks forced true."""
import os
import tempfile

from patcher.crc_disable_patcher import CRCDisablePatcher


def _patch(tmp: str, rel: str, content: str, **kw):
    p = os.path.join(tmp, "smali", *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(content)
    n = CRCDisablePatcher(tmp, log_callback=lambda *_: None, **kw).patch()
    with open(p, encoding="utf-8") as f:
        return n, f.read()


def _bool_method(name: str) -> str:
    return (
        f".method public {name}()Z\n"
        "    .locals 1\n"
        "    invoke-static {}, Ljava/util/zip/CRC32;->getValue()J\n"
        "    move-result v0\n"
        "    return v0\n"
        ".end method\n"
    )


def _int_method(name: str) -> str:
    return (
        f".method public {name}()I\n"
        "    .locals 1\n"
        "    const/4 v0, 0x0\n"
        "    return v0\n"
        ".end method\n"
    )


def test_bool_crc_check_returns_true():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "com/example/Integrity.smali", _bool_method("verifyCRC")
        )
        assert n >= 1
        assert "const/4 v0, 0x1" in content
        assert "move-result" not in content


def test_int_compute_untouched():
    # verifyCRC returning int must NOT be rewritten (ret filter "Z").
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "com/example/Integrity.smali", _int_method("verifyCRC")
        )
        assert n == 0
        assert "const/4 v0, 0x0" in content


def test_checksum_variant():
    with tempfile.TemporaryDirectory() as tmp:
        n, _ = _patch(
            tmp, "com/example/Integrity.smali",
            _bool_method("verifyChecksum"),
        )
        assert n >= 1


def test_idempotent():
    with tempfile.TemporaryDirectory() as tmp:
        rel = "com/example/Integrity.smali"
        _w = os.path.join(tmp, "smali", *rel.split("/"))
        os.makedirs(os.path.dirname(_w), exist_ok=True)
        with open(_w, "w", encoding="utf-8") as f:
            f.write(_bool_method("verifyCRC"))
        p = CRCDisablePatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 1
        assert p.patch() == 0


def test_native_method_skipped():
    with tempfile.TemporaryDirectory() as tmp:
        content = (
            ".method public native verifyCRC()Z\n"
            ".end method\n"
        )
        n, out = _patch(tmp, "com/example/Integrity.smali", content)
        assert n == 0
        assert "native" in out
