"""Test PairIPPatcher — static manifest + smali bypass, idempotent."""
import os
import tempfile

from patcher.pairip_patcher import PairIPPatcher


def _w(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def _r(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def _manifest() -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<manifest xmlns:android="http://schemas.android.com/apk/res/android"'
        ' package="com.example.app">\n'
        '    <uses-permission android:name="com.android.vending.CHECK_LICENSE"/>\n'
        '    <application android:name="com.pairip.application.Application">\n'
        '        <activity android:name="com.pairip.licensecheck.LicenseActivity"\n'
        '            android:exported="true"/>\n'
        '        <provider\n'
        '            android:name="com.pairip.licensecheck.LicenseContentProvider"\n'
        '            android:authorities="com.example.app.com.pairip.licensecheck.LicenseContentProvider"/>\n'
        '        <activity android:name="com.example.app.MainActivity"/>\n'
        '    </application>\n'
        '</manifest>\n'
    )


def _provider_smali() -> str:
    return (
        ".class public Lcom/pairip/licensecheck/LicenseContentProvider;\n"
        ".super Landroid/content/ContentProvider;\n"
        ".method public onCreate()Z\n"
        "    .locals 1\n"
        "    invoke-static {}, Lcom/pairip/Setup;->a()V\n"
        "    const/4 v0, 0x0\n"
        "    return v0\n"
        ".end method\n"
    )


def _client_smali() -> str:
    return (
        ".class public Lcom/pairip/licensecheck/LicenseClient;\n"
        ".method public checkLicense(Landroid/content/Context;)V\n"
        "    .locals 2\n"
        "    invoke-static {}, Lcom/pairip/Setup;->b()V\n"
        "    return-void\n"
        ".end method\n"
    )


def test_manifest_components_removed():
    with tempfile.TemporaryDirectory() as tmp:
        _w(os.path.join(tmp, "AndroidManifest.xml"), _manifest())
        p = PairIPPatcher(tmp, log_callback=lambda *_: None)
        n = p.patch()
        assert n >= 1
        m = _r(os.path.join(tmp, "AndroidManifest.xml"))
        assert "LicenseActivity" not in m
        assert "LicenseContentProvider" not in m
        assert "CHECK_LICENSE" not in m
        # The real app activity is preserved.
        assert "com.example.app.MainActivity" in m


def test_smali_provider_and_client_neutralized():
    with tempfile.TemporaryDirectory() as tmp:
        prov = os.path.join(
            tmp, "smali", "com", "pairip", "licensecheck",
            "LicenseContentProvider.smali",
        )
        client = os.path.join(
            tmp, "smali", "com", "pairip", "licensecheck",
            "LicenseClient.smali",
        )
        _w(prov, _provider_smali())
        _w(client, _client_smali())
        p = PairIPPatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 2
        pc = _r(prov)
        assert "const/4 v0, 0x1" in pc  # onCreate -> true
        assert "invoke-static {}, Lcom/pairip/Setup;->a()V" not in pc
        cc = _r(client)
        assert "invoke-static {}, Lcom/pairip/Setup;->b()V" not in cc


def test_idempotent_second_run_patches_zero():
    with tempfile.TemporaryDirectory() as tmp:
        _w(os.path.join(tmp, "AndroidManifest.xml"), _manifest())
        prov = os.path.join(
            tmp, "smali", "com", "pairip", "licensecheck",
            "LicenseContentProvider.smali",
        )
        _w(prov, _provider_smali())
        p1 = PairIPPatcher(tmp, log_callback=lambda *_: None)
        assert p1.patch() >= 1
        p2 = PairIPPatcher(tmp, log_callback=lambda *_: None)
        assert p2.patch() == 0


def test_unrelated_app_untouched():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(tmp, "smali", "com", "example", "App.smali")
        original = (
            ".class public Lcom/example/App;\n"
            ".method public onCreate()Z\n"
            "    .locals 1\n"
            "    const/4 v0, 0x0\n"
            "    return v0\n"
            ".end method\n"
        )
        _w(smali, original)
        p = PairIPPatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() == 0
        assert _r(smali) == original
