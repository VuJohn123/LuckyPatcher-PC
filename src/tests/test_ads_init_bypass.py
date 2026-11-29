"""Test AdsInitBypassPatcher — neutralize ad-SDK init/load methods."""
import os
import tempfile

from patcher.ads_init_bypass import AdsInitBypassPatcher


def _w(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def _r(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def _admob_smali() -> str:
    return (
        ".class public Lcom/google/android/gms/ads/MobileAds;\n"
        ".method public static initialize(Landroid/content/Context;)V\n"
        "    .locals 2\n"
        "    invoke-static {}, Lcom/x;->foo()V\n"
        "    return-void\n"
        ".end method\n"
    )


def test_admob_initialize_returns_void():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(
            tmp, "smali", "com", "google", "android", "gms", "ads",
            "MobileAds.smali",
        )
        _w(smali, _admob_smali())
        p = AdsInitBypassPatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 1
        content = _r(smali)
        assert "return-void" in content
        # Original invoke removed.
        assert "invoke-static {}, Lcom/x;->foo()V" not in content


def test_adrequest_builder_returns_object():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(
            tmp, "smali", "com", "google", "android", "gms", "ads",
            "AdRequest$Builder.smali",
        )
        _w(smali, (
            ".class public Lcom/google/android/gms/ads/AdRequest$Builder;\n"
            ".method public build()"
            "Lcom/google/android/gms/ads/AdRequest;\n"
            "    .locals 1\n"
            "    invoke-direct {}, Lcom/x;->y()V\n"
            "    return-object v0\n"
            ".end method\n"
        ))
        p = AdsInitBypassPatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 1
        content = _r(smali)
        assert "return-object v0" in content


def test_native_method_skipped():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(
            tmp, "smali", "com", "google", "android", "gms", "ads",
            "X.smali",
        )
        _w(smali, (
            ".class public Lcom/google/android/gms/ads/X;\n"
            ".method public native loadAd(Landroid/content/Context;)V\n"
            ".end method\n"
        ))
        p = AdsInitBypassPatcher(tmp, log_callback=lambda *_: None)
        # Native method must not be rewritten.
        assert p.patch() == 0


def test_unrelated_file_untouched():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(tmp, "smali", "com", "example", "App.smali")
        original = (
            ".class public Lcom/example/App;\n"
            ".method public build()V\n"
            "    .locals 0\n"
            "    return-void\n"
            ".end method\n"
        )
        _w(smali, original)
        p = AdsInitBypassPatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() == 0
        assert _r(smali) == original


def test_facebook_loadad_neutralized():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(
            tmp, "smali", "com", "facebook", "ads", "InterstitialAd.smali"
        )
        _w(smali, (
            ".class public Lcom/facebook/ads/InterstitialAd;\n"
            ".method public loadAd()V\n"
            "    .locals 1\n"
            "    invoke-virtual {}, Lcom/x;->z()V\n"
            "    return-void\n"
            ".end method\n"
        ))
        p = AdsInitBypassPatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 1
        content = _r(smali)
        assert "invoke-virtual {}, Lcom/x;->z()V" not in content
