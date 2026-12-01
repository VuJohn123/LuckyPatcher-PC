"""Test SignatureKillerPatcher (LP 12.10.8 SteweEliteModder)."""
import os
import tempfile

from patcher.signature_killer_patcher import SignatureKillerPatcher


def _w(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def _r(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_patch_verify_method_body():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(tmp, "smali", "A.smali")
        _w(smali, (
            ".class public LA;\n"
            ".method public verifySignature()Z\n"
            "    .registers 1\n"
            "    const/4 v0, 0x0\n"
            "    return v0\n"
            ".end method\n"
        ))
        p = SignatureKillerPatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 1
        out = _r(smali)
        assert "const/4 v0, 0x1" in out


def test_patch_check_signatures_call():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(tmp, "smali", "B.smali")
        _w(smali, (
            ".class public LB;\n"
            ".method public test()V\n"
            "    .registers 2\n"
            "    invoke-virtual {v0, v1}, "
            "Landroid/content/pm/PackageManager;->"
            "checkSignatures(Ljava/lang/String;Ljava/lang/String;)I\n"
            "    move-result v0\n"
            "    return-void\n"
            ".end method\n"
        ))
        p = SignatureKillerPatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 1
        out = _r(smali)
        assert "const/4 v0, 0x0" in out


def test_patch_digest_is_equal():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(tmp, "smali", "C.smali")
        _w(smali, (
            ".class public LC;\n"
            ".method public test()V\n"
            "    .registers 2\n"
            "    invoke-static {v0, v1}, "
            "Ljava/security/MessageDigest;->isEqual([B[B)Z\n"
            "    move-result v0\n"
            "    return-void\n"
            ".end method\n"
        ))
        p = SignatureKillerPatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 1
        out = _r(smali)
        assert "const/4 v0, 0x1" in out


def test_clean_file_skips():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(tmp, "smali", "D.smali")
        _w(smali, (
            ".class public LD;\n"
            ".method public foo()V\n"
            "    .registers 1\n"
            "    return-void\n"
            ".end method\n"
        ))
        p = SignatureKillerPatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() == 0


def test_idempotent():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(tmp, "smali", "E.smali")
        _w(smali, (
            ".class public LE;\n"
            ".method public verifySignature()Z\n"
            "    .registers 1\n"
            "    const/4 v0, 0x0\n"
            "    return v0\n"
            ".end method\n"
        ))
        p = SignatureKillerPatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 1
        p2 = SignatureKillerPatcher(tmp, log_callback=lambda *_: None)
        assert p2.patch() == 0
