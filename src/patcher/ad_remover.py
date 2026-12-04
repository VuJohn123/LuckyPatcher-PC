"""Ad remover — xóa ad activities khỏi AndroidManifest."""
from __future__ import annotations

import os
import re

from patcher.base import BasePatcher

# Default ad-SDK manifest components removed when no analyzer-supplied list is
# available (standalone `patch()` / tests). The pipeline path passes the real
# per-APK list via remove_activities(); this is the conservative fallback.
DEFAULT_AD_ACTIVITIES = (
    "com.google.android.gms.ads.AdActivity",            # AdMob
    "com.facebook.ads.AudienceNetworkActivity",         # Meta AN
    "com.applovin.adview.AppLovinInterstitialActivity",  # AppLovin
    "com.applovin.adview.AppLovinRewardedAdActivity",
    "com.unity3d.ads.view.UnityAdsFullscreenActivity",  # Unity Ads
    "com.ironsource.mediationsdk.controller.InterstitialActivity",  # ironSource
    "com.ironsource.mediationsdk.controller.MediaControllerActivity",
    "com.vungle.ads.VungleActivity",                    # Vungle
    "com.bytedance.sdk.openadsdk.activity.TTActivity",  # Pangle
    "com.chartboost.sdk.ChartboostActivity",            # Chartboost
    "com.adcolony.sdk.AdColonyInterstitialActivity",    # AdColony
    "com.mopub.mobileads.MoPubActivity",                # MoPub
    "com.inmobi.ads.InMobiActivity",                    # InMobi
)

DEFAULT_AD_RECEIVERS: tuple[str, ...] = ()


class AdRemover(BasePatcher):
    def __init__(self, decompiled_path, log_callback=print, file_cache=None):
        super().__init__(decompiled_path, log_callback, file_cache)
        self.manifest_path = os.path.join(
            decompiled_path, "AndroidManifest.xml"
        )

    def _remove_components(self, names, tag) -> bool:
        try:
            content = self._read(self.manifest_path)
        except OSError:
            return False
        original = content
        for n in names:
            pat = (rf'<{tag}[^>]*android:name="'
                   + re.escape(n) + r'"[^/]*/?>')
            content = re.sub(pat, "", content, flags=re.DOTALL)
        if content != original:
            self._write(self.manifest_path, content)
            return True
        return False

    def remove_activities(self, ad_activities) -> bool:
        return self._remove_components(ad_activities, "activity")

    def remove_receivers(self, ad_receivers) -> bool:
        return self._remove_components(ad_receivers, "receiver")

    def patch(self) -> int:
        """Standalone default pass — strip known ad-SDK components."""
        removed = 0
        if self.remove_activities(DEFAULT_AD_ACTIVITIES):
            removed += 1
        if self.remove_receivers(DEFAULT_AD_RECEIVERS):
            removed += 1
        return removed
