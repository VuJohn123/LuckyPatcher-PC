"""Test AdsRewardPatcher — zero-length rewarded ad that still grants.

Covers the three tiers: reward-fire (Tier 1, guarded), ready→true (Tier 2a),
load→no-op (Tier 2b), plus the abstract/native skip and the fire safety guard.
"""
import os
import tempfile

from patcher.ads_reward_patcher import AdsRewardPatcher


def _w(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def _r(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def _patch(tmp: str) -> AdsRewardPatcher:
    return AdsRewardPatcher(tmp, log_callback=lambda *_: None)


# --------------------------------------------------------------------------- #
# Tier 1 — reward-fire
# --------------------------------------------------------------------------- #
def _admob_rewarded_smali() -> str:
    # show(Activity, OnUserEarnedRewardListener) — both descriptors present.
    return (
        ".class public Lcom/google/android/gms/ads/rewarded/RewardedAd;\n"
        ".method public show(Landroid/app/Activity;"
        "Lcom/google/android/gms/ads/OnUserEarnedRewardListener;)V\n"
        "    .locals 3\n"
        "    invoke-virtual {p0}, Lcom/x;->realShow()V\n"
        "    return-void\n"
        ".end method\n"
    )


def _reward_item_class() -> str:
    # Legacy RewardItem is a constructable class with (String, int) ctor.
    return (
        ".class public Lcom/google/android/gms/ads/reward/RewardItem;\n"
        ".method public constructor <init>(Ljava/lang/String;I)V\n"
        "    .locals 0\n"
        "    invoke-direct {p0}, Ljava/lang/Object;-><init>()V\n"
        "    return-void\n"
        ".end method\n"
    )


def _write_reward_item(tmp: str, body: str) -> str:
    path = os.path.join(
        tmp, "smali", "com", "google", "android", "gms", "ads",
        "reward", "RewardItem.smali",
    )
    _w(path, body)
    return path


def _write_admob_listener(tmp: str) -> str:
    path = os.path.join(
        tmp, "smali", "com", "google", "android", "gms", "ads",
        "OnUserEarnedRewardListener.smali",
    )
    _w(path, (
        ".class public interface abstract "
        "Lcom/google/android/gms/ads/OnUserEarnedRewardListener;\n"
        ".method public abstract onUserEarnedReward("
        "Lcom/google/android/gms/ads/reward/RewardItem;)V\n"
        ".end method\n"
    ))
    return path


def test_admob_reward_fires_listener():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(
            tmp, "smali", "com", "google", "android", "gms", "ads",
            "rewarded", "RewardedAd.smali",
        )
        _w(smali, _admob_rewarded_smali())
        _write_reward_item(tmp, _reward_item_class())
        _write_admob_listener(tmp)
        n = _patch(tmp).patch()
        assert n >= 1
        content = _r(smali)
        # Reward fired synchronously with amount 0.
        assert "const/4 v1, 0x0" in content
        assert (
            "invoke-interface {p2, v0}, "
            "Lcom/google/android/gms/ads/OnUserEarnedRewardListener;"
            "->onUserEarnedReward("
            "Lcom/google/android/gms/ads/reward/RewardItem;)V"
        ) in content
        # Original ad render removed.
        assert "realShow" not in content


def test_applovin_reward_fires_listener():
    with tempfile.TemporaryDirectory() as tmp:
        # Static show(MaxAd, Activity, MaxRewardedAdListener) — listener is p2.
        smali = os.path.join(
            tmp, "smali", "com", "applovin", "mediation", "ads",
            "MaxRewardedAd.smali",
        )
        _w(smali, (
            ".class public Lcom/applovin/mediation/ads/MaxRewardedAd;\n"
            ".method public static show("
            "Lcom/applovin/mediation/ads/MaxAd;"
            "Landroid/app/Activity;"
            "Lcom/applovin/mediation/ads/MaxRewardedAdListener;)V\n"
            "    .locals 1\n"
            "    invoke-static {}, Lcom/x;->realShow()V\n"
            "    return-void\n"
            ".end method\n"
        ))
        # Reward class + listener interface (MaxAd param is forwarded through).
        _w(os.path.join(
            tmp, "smali", "com", "applovin", "mediation", "ads",
            "MaxReward.smali",
        ), (
            ".class public Lcom/applovin/mediation/ads/MaxReward;\n"
            ".method public constructor <init>(Ljava/lang/String;I)V\n"
            "    .locals 0\n"
            "    invoke-direct {p0}, Ljava/lang/Object;-><init>()V\n"
            "    return-void\n"
            ".end method\n"
        ))
        _w(os.path.join(
            tmp, "smali", "com", "applovin", "mediation", "ads",
            "MaxRewardedAdListener.smali",
        ), (
            ".class public interface abstract "
            "Lcom/applovin/mediation/ads/MaxRewardedAdListener;\n"
            ".method public abstract onRewardedAdReceivedReward("
            "Lcom/applovin/mediation/ads/MaxAd;"
            "Lcom/applovin/mediation/ads/MaxReward;)V\n"
            ".end method\n"
        ))
        assert _patch(tmp).patch() >= 1
        content = _r(smali)
        # Listener (p2) + forwarded MaxAd (p0) + synthesised reward (v0).
        assert (
            "invoke-interface {p2, p0, v0}, "
            "Lcom/applovin/mediation/ads/MaxRewardedAdListener;"
            "->onRewardedAdReceivedReward("
            "Lcom/applovin/mediation/ads/MaxAd;"
            "Lcom/applovin/mediation/ads/MaxReward;)V"
        ) in content
        assert "realShow" not in content


def test_fire_guard_skips_when_reward_type_absent():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(
            tmp, "smali", "com", "google", "android", "gms", "ads",
            "rewarded", "Weird.smali",
        )
        # Listener present but the RewardItem class is absent → no fire.
        original = (
            ".class public Lcom/google/android/gms/ads/rewarded/Weird;\n"
            ".method public show(Landroid/app/Activity;"
            "Lcom/google/android/gms/ads/OnUserEarnedRewardListener;)V\n"
            "    .locals 1\n"
            "    return-void\n"
            ".end method\n"
        )
        _w(smali, original)
        # Listener is present, but the RewardItem class is absent → no fire.
        _write_admob_listener(tmp)
        _patch(tmp).patch()
        # File unchanged by the fire tier (no RewardItem class present).
        assert _r(smali) == original


def test_fire_guard_skips_interface_reward_type():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(
            tmp, "smali", "com", "google", "android", "gms", "ads",
            "rewarded", "NextGen.smali",
        )
        original = (
            ".class public Lcom/google/android/gms/ads/rewarded/NextGen;\n"
            ".method public show(Landroid/app/Activity;"
            "Lcom/google/android/gms/ads/OnUserEarnedRewardListener;)V\n"
            "    .locals 1\n"
            "    return-void\n"
            ".end method\n"
        )
        _w(smali, original)
        # Next-gen RewardItem is an interface → cannot invoke-direct <init>.
        _write_reward_item(
            tmp,
            ".class public interface abstract "
            "Lcom/google/android/gms/ads/reward/RewardItem;\n"
            ".method public abstract getAmount()I\n"
            ".end method\n",
        )
        # Listener is present and declares the method, so the *only* reason to
        # skip is the non-constructable (interface) reward type.
        _write_admob_listener(tmp)
        _patch(tmp).patch()
        assert _r(smali) == original


# --------------------------------------------------------------------------- #
# Tier 2a — ready/available → true
# --------------------------------------------------------------------------- #
def test_ready_getter_returns_true():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(
            tmp, "smali", "com", "google", "android", "gms", "ads",
            "rewarded", "RewardedAd.smali",
        )
        _w(smali, (
            ".class public Lcom/google/android/gms/ads/rewarded/RewardedAd;\n"
            ".method public isLoaded()Z\n"
            "    .locals 1\n"
            "    const/4 v0, 0x0\n"
            "    return v0\n"
            ".end method\n"
        ))
        assert _patch(tmp).patch() >= 1
        content = _r(smali)
        assert "const/4 v0, 0x1" in content  # forced true


# --------------------------------------------------------------------------- #
# Tier 2b — load/prepare → no-op
# --------------------------------------------------------------------------- #
def test_load_neutralised():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(
            tmp, "smali", "com", "applovin", "sdk", "MaxRewardedAd.smali"
        )
        _w(smali, (
            ".class public Lcom/applovin/sdk/MaxRewardedAd;\n"
            ".method public loadRewardedAd()V\n"
            "    .locals 1\n"
            "    invoke-virtual {}, Lcom/x;->fetch()V\n"
            "    return-void\n"
            ".end method\n"
        ))
        assert _patch(tmp).patch() >= 1
        content = _r(smali)
        assert "invoke-virtual {}, Lcom/x;->fetch()V" not in content


# --------------------------------------------------------------------------- #
# Tier 3 — app-level completion heuristic
# --------------------------------------------------------------------------- #
def test_completion_flag_forced_true():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(
            tmp, "smali", "com", "applovin", "mediation", "ads",
            "RewardState.smali",
        )
        _w(smali, (
            ".class public Lcom/applovin/mediation/ads/RewardState;\n"
            ".method public isRewarded()Z\n"
            "    .locals 1\n"
            "    const/4 v0, 0x0\n"
            "    return v0\n"
            ".end method\n"
        ))
        assert _patch(tmp).patch() >= 1
        content = _r(smali)
        assert "const/4 v0, 0x1" in content  # forced true


def test_completion_ignores_non_boolean_and_non_ad():
    with tempfile.TemporaryDirectory() as tmp:
        # Non-ad package: must be untouched even with a matching name.
        app = os.path.join(tmp, "smali", "com", "example", "App.smali")
        app_src = (
            ".class public Lcom/example/App;\n"
            ".method public isRewarded()Z\n"
            "    .locals 1\n"
            "    const/4 v0, 0x0\n"
            "    return v0\n"
            ".end method\n"
        )
        _w(app, app_src)
        # Ad package but a non-boolean overload: must be untouched.
        ad = os.path.join(
            tmp, "smali", "com", "applovin", "mediation", "ads", "X.smali"
        )
        ad_src = (
            ".class public Lcom/applovin/mediation/ads/X;\n"
            ".method public isRewarded(Ljava/lang/String;)Z\n"
            "    .locals 1\n"
            "    const/4 v0, 0x0\n"
            "    return v0\n"
            ".end method\n"
        )
        _w(ad, ad_src)
        assert _patch(tmp).patch() == 0
        assert _r(app) == app_src
        assert _r(ad) == ad_src


# --------------------------------------------------------------------------- #
# Safety / no-ops
# --------------------------------------------------------------------------- #
def test_native_method_skipped():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(
            tmp, "smali", "com", "google", "android", "gms", "ads",
            "rewarded", "X.smali",
        )
        _w(smali, (
            ".class public Lcom/google/android/gms/ads/rewarded/X;\n"
            ".method public native isLoaded()Z\n"
            ".end method\n"
        ))
        assert _patch(tmp).patch() == 0


def test_unrelated_file_untouched():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(tmp, "smali", "com", "example", "App.smali")
        original = (
            ".class public Lcom/example/App;\n"
            ".method public isLoaded()Z\n"
            "    .locals 1\n"
            "    const/4 v0, 0x0\n"
            "    return v0\n"
            ".end method\n"
        )
        _w(smali, original)
        assert _patch(tmp).patch() == 0
        assert _r(smali) == original
