"""Test LicensePatcher known-class validator pass + keyword engine."""
import os
import tempfile

from patcher.license_patcher import LicensePatcher


def _w(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def _r(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def _lvl_smali(class_name: str, method: str, ret: str, body: str) -> str:
    return (
        f".class public Lcom/google/android/vending/licensing/{class_name};\n"
        f".method public {method}() {ret}\n"
        f"{body}"
        ".end method\n"
    )


def test_allowaccess_forced_true():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(
            tmp, "smali", "com", "google", "android", "vending", "licensing",
            "Policy.smali",
        )
        _w(smali, _lvl_smali(
            "Policy", "allowAccess", "Z",
            "    .locals 1\n    const/4 v0, 0x0\n    return v0\n",
        ))
        p = LicensePatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 1
        assert "const/4 v0, 0x1" in _r(smali)


def test_licensevalidator_verify_true():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(
            tmp, "smali", "com", "google", "android", "vending", "licensing",
            "LicenseValidator.smali",
        )
        _w(smali, _lvl_smali(
            "LicenseValidator", "verify", "Z",
            "    .locals 1\n    invoke-static {}, Lcom/x;->y()Z\n"
            "    move-result v0\n    return v0\n",
        ))
        p = LicensePatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 1
        c = _r(smali)
        assert "invoke-static {}, Lcom/x;->y()Z" not in c


def test_checkaccess_void():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(
            tmp, "smali", "com", "google", "android", "vending", "licensing",
            "LicenseChecker.smali",
        )
        _w(smali, (
            ".class public Lcom/google/android/vending/licensing/LicenseChecker;\n"
            ".method public checkAccess()V\n"
            "    .locals 1\n"
            "    invoke-static {}, Lcom/x;->z()V\n"
            "    return-void\n"
            ".end method\n"
        ))
        p = LicensePatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 1
        assert "invoke-static {}, Lcom/x;->z()V" not in _r(smali)


def test_amazon_verify_true():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(
            tmp, "smali", "com", "amazon", "venezia", "Lic.smali",
        )
        _w(smali, (
            ".class public Lcom/amazon/venezia/Lic;\n"
            ".method public verify()Z\n"
            "    .locals 1\n"
            "    const/4 v0, 0x0\n"
            "    return v0\n"
            ".end method\n"
        ))
        p = LicensePatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 1
        assert "const/4 v0, 0x1" in _r(smali)


def test_unrelated_verify_untouched():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(tmp, "smali", "com", "example", "Util.smali")
        original = (
            ".class public Lcom/example/Util;\n"
            ".method public verify()Z\n"
            "    .locals 1\n"
            "    const/4 v0, 0x0\n"
            "    return v0\n"
            ".end method\n"
        )
        _w(smali, original)
        p = LicensePatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() == 0
        assert _r(smali) == original


def test_idempotent():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(
            tmp, "smali", "com", "google", "android", "vending", "licensing",
            "Policy.smali",
        )
        _w(smali, _lvl_smali(
            "Policy", "allowAccess", "Z",
            "    .locals 1\n    const/4 v0, 0x0\n    return v0\n",
        ))
        assert LicensePatcher(tmp, log_callback=lambda *_: None).patch() >= 1
        assert LicensePatcher(tmp, log_callback=lambda *_: None).patch() == 0
