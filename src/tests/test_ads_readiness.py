"""Test AdsInitBypass readiness probes (isAdReady/isReady/isLoaded -> true)."""
import os
import tempfile

from patcher.ads_init_bypass import AdsInitBypassPatcher


def _patch_one(tmp, pkg_parts, class_name, method_sig, body):
    smali = os.path.join(tmp, "smali", *pkg_parts, f"{class_name}.smali")
    os.makedirs(os.path.dirname(smali), exist_ok=True)
    with open(smali, "w", encoding="utf-8") as f:
        f.write(
            f".class public L{'/'.join(pkg_parts)}/{class_name};\n"
            f"{method_sig}\n{body}.end method\n"
        )
    n = AdsInitBypassPatcher(tmp, log_callback=lambda *_: None).patch()
    with open(smali, encoding="utf-8") as f:
        return n, f.read()


def test_ironsource_isadready_true():
    with tempfile.TemporaryDirectory() as tmp:
        n, c = _patch_one(
            tmp, ["com", "ironsource", "mediation"], "IronSource",
            ".method public isAdReady(Ljava/lang/String;)Z",
            "    .locals 1\n    invoke-virtual {}, Lcom/x;->a()Z\n"
            "    move-result v0\n    return v0\n",
        )
        assert n >= 1
        assert "const/4 v0, 0x1" in c


def test_applovin_isready_true():
    with tempfile.TemporaryDirectory() as tmp:
        n, c = _patch_one(
            tmp, ["com", "applovin", "sdk"], "MaxInterstitialAd",
            ".method public isReady()Z",
            "    .locals 1\n    const/4 v0, 0x0\n    return v0\n",
        )
        assert n >= 1
        assert "const/4 v0, 0x1" in c


def test_unity_isloaded_true():
    with tempfile.TemporaryDirectory() as tmp:
        n, c = _patch_one(
            tmp, ["com", "unity3d", "ads"], "UnityAds",
            ".method public static isLoaded(Ljava/lang/String;)Z",
            "    .locals 1\n    const/4 v0, 0x0\n    return v0\n",
        )
        assert n >= 1
        assert "const/4 v0, 0x1" in c


def test_vungle_isadready_true():
    with tempfile.TemporaryDirectory() as tmp:
        n, c = _patch_one(
            tmp, ["com", "vungle", "ads"], "VungleInterstitial",
            ".method public isAdReady()Z",
            "    .locals 1\n    const/4 v0, 0x0\n    return v0\n",
        )
        assert n >= 1
        assert "const/4 v0, 0x1" in c
