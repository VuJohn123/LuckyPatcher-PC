"""
Ads init-bypass patcher — LP parity for the per-SDK method layer.

Manifest removal + URL/string replacement (ads_blocklist.py) is partial: the
ad SDK still initializes and may no-op silently or crash. LP additionally
neutralizes the SDK's *init / load* methods so the ad path returns early:

  - AdMob:    MobileAds.initialize(...)        → return-void
              AdRequest$Builder.build()         → return null
              InterstitialAd.loadAd(...)        → return-void
  - Facebook: InterstitialAd.loadAd(...)        → return-void
  - Unity:    <init> of ad unit / load          → return-void
  - AppLovin: initialize / loadInterstitial     → return-void
  - ironSource, Vungle, Chartboost, AdColony, MoPub, Pangle (ByteDance),
    Mintegral, Amazon Ads, InMobi, StartApp: init / load* / show* → void

Each target is matched by class-name hint + method name; the method body is
replaced with an early return of the correct type (void / object / boolean).
Conservative: only rewrites methods whose signature we can classify, and skips
abstract/native methods (rewriting those breaks apktool).
"""
from __future__ import annotations

import logging
import re

from patcher.base import BasePatcher

logger = logging.getLogger(__name__)

# (class-hint substring, method name, return-kind)
# return-kind: "void" | "object" | "bool" | "true"
_TARGETS: tuple[tuple[str, str, str], ...] = (
    # AdMob / Google Mobile Ads
    ("com/google/android/gms/ads", "initialize", "void"),
    ("com/google/android/gms/ads", "loadAd", "void"),
    ("com/google/android/gms/ads", "build", "object"),  # AdRequest.Builder
    # Facebook Audience Network
    ("com/facebook/ads", "loadAd", "void"),
    ("com/facebook/ads", "initialize", "void"),
    # Unity Ads
    ("com/unity3d/ads", "load", "void"),
    ("com/unity3d/services/ads", "initialize", "void"),
    # AppLovin
    ("com/applovin", "initialize", "void"),
    ("com/applovin", "loadInterstitial", "void"),
    ("com/applovin", "loadRewardedAd", "void"),
    # ironSource
    ("com/ironsource", "init", "void"),
    ("com/ironsource", "loadInterstitial", "void"),
    ("com/ironsource", "loadRewardedVideo", "void"),
    # Vungle
    ("com/vungle", "init", "void"),
    ("com/vungle", "loadAd", "void"),
    ("com/vungle", "loadInterstitial", "void"),
    # Chartboost
    ("com/chartboost", "init", "void"),
    ("com/chartboost", "cacheInterstitial", "void"),
    ("com/chartboost", "showInterstitial", "void"),
    # AdColony
    ("com/adcolony", "init", "void"),
    ("com/adcolony", "loadInterstitial", "void"),
    ("com/adcolony", "loadRewardedVideo", "void"),
    # MoPub
    ("com/mopub", "initialize", "void"),
    ("com/mopub", "loadAd", "void"),
    ("com/mopub", "loadInterstitial", "void"),
    # Pangle / ByteDance
    ("com/bytedance", "init", "void"),
    ("com/bytedance", "loadInterstitial", "void"),
    ("com/bytedance", "loadRewardedAd", "void"),
    # Mintegral
    ("com/mintegral", "init", "void"),
    ("com/mintegral", "loadInterstitial", "void"),
    ("com/mintegral", "loadRewardedVideo", "void"),
    # Amazon Ads
    ("com/amazon/device/ads", "initialize", "void"),
    ("com/amazon/device/ads", "loadAd", "void"),
    # InMobi
    ("com/inmobi", "init", "void"),
    ("com/inmobi", "loadInterstitial", "void"),
    ("com/inmobi", "loadRewardedAd", "void"),
    # StartApp
    ("com/startapp", "init", "void"),
    ("com/startapp", "loadAd", "void"),
    ("com/startapp", "showInterstitial", "void"),
    # --- Readiness probes: force "an ad is ready" so the app doesn't stall ---
    # ironSource / LevelPlay (same SDK package)
    ("com/ironsource", "isAdReady", "true"),
    ("com/ironsource", "showAd", "void"),
    # AppLovin MAX
    ("com/applovin", "isReady", "true"),
    ("com/applovin", "showInterstitial", "void"),
    ("com/applovin", "showRewardedAd", "void"),
    # Unity Ads
    ("com/unity3d", "isLoaded", "true"),
    # Vungle
    ("com/vungle", "isAdReady", "true"),
    # Pangle / ByteDance
    ("com/bytedance", "isAdReady", "true"),
    # Mintegral
    ("com/mintegral", "isReady", "true"),
    # Chartboost
    ("com/chartboost", "isReady", "true"),
    # MoPub
    ("com/mopub", "hasAd", "true"),
)

# public/private/protected/static/final/... modifiers before the method name.
_MODS = r"(?:(?:public|private|protected|static|final|synthetic|bridge)\s+)+"


def _method_regex(method: str) -> re.Pattern:
    """Match a whole method definition by name (any signature)."""
    return re.compile(
        r"\.method\s+" + _MODS + re.escape(method)
        + r"\([^)]*\)[^\n]*\n"
        r".*?"
        r"\.end\s+method",
        re.DOTALL,
    )


_COMPILED = [
    (hint, method, kind, _method_regex(method))
    for hint, method, kind in _TARGETS
]


def _early_return(kind: str) -> str:
    if kind == "object":
        return "    .locals 1\n    const/4 v0, 0x0\n    return-object v0\n"
    if kind == "bool":
        return "    .locals 1\n    const/4 v0, 0x0\n    return v0\n"
    if kind == "true":
        return "    .locals 1\n    const/4 v0, 0x1\n    return v0\n"
    return "    .locals 0\n    return-void\n"


class AdsInitBypassPatcher(BasePatcher):
    """Neutralize ad-SDK init/load methods (early return)."""

    def bypass(self) -> int:
        self.log("[*] [AdsInitBypass] Neutralizing ad SDK init/load methods")

        # Prefilter: only files whose path or body references an ad SDK.
        hints = tuple(dict.fromkeys(h for h, _, _ in _TARGETS))
        # Shorten class hints to a path token for the path prefilter.
        path_hints = tuple(
            h.replace("/", "_") for h in hints
        ) + (
            "gms/ads", "facebook/ads", "unity3d", "applovin",
            "ironsource", "vungle", "chartboost", "adcolony", "mopub",
            "bytedance", "mintegral", "amazon/device/ads", "inmobi",
            "startapp",
        )

        def _transform(content: str, filepath: str) -> str | None:
            # Path-based hint match: only apply the targets whose class hint
            # appears in the file path, to avoid cross-patching.
            norm = filepath.replace("\\", "/")
            original = content
            for hint, _method, kind, regex in _COMPILED:
                token = hint.split("/")[-1]  # e.g. "ads", "applovin"
                if hint not in norm and token not in norm:
                    continue
                for match in regex.finditer(content):
                    full = match.group(0)
                    head = full.split("\n", 1)[0]
                    # Skip abstract/native — rewriting breaks apktool.
                    if " abstract" in head or " native" in head:
                        continue
                    # Skip methods carrying complex annotations.
                    if ".annotation" in full.split(".end method")[0]:
                        continue
                    replacement = head + "\n" + _early_return(kind) + ".end method"
                    content = content.replace(full, replacement, 1)
                    break  # one rewrite per (file, target)
            return content if content != original else None

        return self.patch_files(
            _transform,
            path_hints=path_hints,
            label="AdsInitBypass",
        )

    def patch(self) -> int:
        return self.bypass()
