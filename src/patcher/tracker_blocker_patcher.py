"""
Tracker / analytics blocker — stub out telemetry SDK entry points.

Neutralizes the ``log`` / ``track`` methods of common analytics & crash SDKs so
the app keeps working but stops emitting telemetry:

  - Firebase Analytics  ``FirebaseAnalytics;->logEvent(...)``
  - Crashlytics         ``CrashlyticsCore;->logEvent(...)``
  - AppsFlyer           ``AppsFlyerLib;->logEvent / trackEvent(...)``
  - Adjust              ``Adjust;->trackEvent(...)``
  - Mixpanel            ``MixpanelAPI;->track(...)``

Each target is scoped by class-name hint (path match) so a generic method name
like ``track`` is only rewritten inside the matching SDK. Idempotent and
conservative (abstract/native/annotated methods skipped; second run = 0).
"""
from __future__ import annotations

import logging

from patcher.base import BasePatcher
from patcher.smali_transforms import neutralize

logger = logging.getLogger(__name__)

# (class-hint, method, return-kind)
_TARGETS: tuple[tuple[str | None, str, str], ...] = (
    # Firebase / Crashlytics
    ("com/google/firebase/analytics", "logEvent", "void"),
    ("com/google/firebase/analytics", "logEventInternal", "void"),
    ("com/google/firebase/crashlytics", "logEvent", "void"),
    ("com/crashlytics/android/core", "logEvent", "void"),
    ("com/crashlytics/android", "logEvent", "void"),
    # Google Analytics (legacy) / Tag Manager
    ("com/google/android/gms/analytics", "send", "void"),
    ("com/google/android/gms/tagmanager", "logEvent", "void"),
    # AppsFlyer
    ("com/appsflyer", "logEvent", "void"),
    ("com/appsflyer", "trackEvent", "void"),
    # Adjust
    ("com/adjust/sdk", "trackEvent", "void"),
    ("com/adjust/sdk", "trackEventV2", "void"),
    # Mixpanel
    ("com/mixpanel/android/mpmetrics", "track", "void"),
    # Amplitude
    ("com/amplitude", "track", "void"),
    ("com/amplitude", "logEvent", "void"),
    # Segment
    ("com/segment/analytics", "track", "void"),
    # Sentry
    ("io/sentry", "captureMessage", "void"),
    ("io/sentry", "captureEvent", "void"),
    # Bugsnag
    ("com/bugsnag/android", "notify", "void"),
    ("com/bugsnag/android", "logEvent", "void"),
    # Instabug
    ("com/instabug", "logEvent", "void"),
    # Rollbar
    ("com/rollbar", "log", "void"),
    # Embrace
    ("io/embrace/android", "logEvent", "void"),
    # App Center (Microsoft)
    ("com/microsoft/appcenter/analytics", "trackEvent", "void"),
    # ACRA
    ("org/acra", "logEvent", "void"),
    # HockeyApp
    ("net/hockeyapp/android", "trackEvent", "void"),
    # Raygun
    ("com/raygun", "logEvent", "void"),
    # Tencent Bugly
    ("com/tencent/bugly", "logEvent", "void"),
    # Datadog
    ("com/datadog/android", "logEvent", "void"),
    # New Relic
    ("com/newrelic/agent/android", "logEvent", "void"),
    # TikTok / ByteDance analytics
    ("com/bytedance/applog", "logEvent", "void"),
    # Facebook analytics
    ("com/facebook/appevents", "logEvent", "void"),
    # OpenTelemetry
    ("io/opentelemetry", "logEvent", "void"),
    # PostHog
    ("com/posthog", "capture", "void"),
    ("com/posthog", "track", "void"),
    # Umeng / Alibaba UT / Baidu
    ("com/umeng/analytics", "onEvent", "void"),
    ("com/taobao/tao", "track", "void"),
    ("com/baidu/mobstat", "logEvent", "void"),
    # Cloudflare / Vungle / IronSource analytics
    ("com/cloudflare", "logEvent", "void"),
    ("com/vungle/analytics", "logEvent", "void"),
    ("com/ironsource/analytics", "logEvent", "void"),
)

_KEYWORDS = (
    "FirebaseAnalytics",
    "Crashlytics",
    "AppsFlyer",
    "com/adjust/sdk",
    "MixpanelAPI",
    "logEvent",
    "trackEvent",
    "trackEventV2",
    "track",
    "notify",
    "send",
    "captureMessage",
    "captureEvent",
    "AppCenter",
    "io/sentry",
    "bugsnag",
    "instabug",
    "segment/analytics",
    "amplitude",
    "rollbar",
    "embrace",
    "org/acra",
    "hockeyapp",
    "raygun",
    "tencent/bugly",
    "datadog/android",
    "newrelic/agent",
    "bytedance/applog",
    "facebook/appevents",
    "io/opentelemetry",
    "posthog",
    "umeng/analytics",
    "taobao/tao",
    "baidu/mobstat",
    "cloudflare",
    "vungle/analytics",
    "ironsource/analytics",
)

# Path tokens that scope each hint to its SDK.
_PATH_HINTS = (
    "firebase/analytics",
    "firebase/crashlytics",
    "crashlytics",
    "appsflyer",
    "adjust/sdk",
    "mixpanel",
    "gms/analytics",
    "gms/tagmanager",
    "amplitude",
    "segment/analytics",
    "io/sentry",
    "bugsnag",
    "instabug",
    "rollbar",
    "embrace",
    "appcenter/analytics",
    "org/acra",
    "hockeyapp",
    "raygun",
    "tencent/bugly",
    "datadog/android",
    "newrelic/agent",
    "bytedance/applog",
    "facebook/appevents",
    "io/opentelemetry",
    "posthog",
    "umeng/analytics",
    "taobao/tao",
    "baidu/mobstat",
    "vungle/analytics",
    "ironsource/analytics",
)


class TrackerBlockerPatcher(BasePatcher):
    """Stub analytics / crash SDK logging methods (early return)."""

    def patch(self) -> int:
        self._log_traced(
            "[*] [TrackerBlocker] Stubbing analytics / crash SDK entry points"
        )

        def _transform(content: str, filepath: str) -> str | None:
            norm = filepath.replace("\\", "/")
            new_content, n = neutralize(content, _TARGETS, norm)
            return new_content if n else None

        return self.patch_files(
            _transform,
            prefilter_keywords=_KEYWORDS,
            path_hints=_PATH_HINTS,
            label="TrackerBlocker",
        )
