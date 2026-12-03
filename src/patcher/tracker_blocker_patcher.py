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
    ("com/google/firebase/analytics", "logEvent", "void"),
    ("com/google/firebase/analytics", "logEventInternal", "void"),
    ("com/crashlytics/android/core", "logEvent", "void"),
    ("com/crashlytics/android", "logEvent", "void"),
    ("com/appsflyer", "logEvent", "void"),
    ("com/appsflyer", "trackEvent", "void"),
    ("com/adjust/sdk", "trackEvent", "void"),
    ("com/adjust/sdk", "trackEventV2", "void"),
    ("com/mixpanel/android/mpmetrics", "track", "void"),
)

_KEYWORDS = (
    "FirebaseAnalytics",
    "Crashlytics",
    "AppsFlyer",
    "com/adjust/sdk",
    "MixpanelAPI",
    "logEvent",
    "trackEvent",
)

# Path tokens that scope each hint to its SDK.
_PATH_HINTS = (
    "firebase/analytics",
    "crashlytics",
    "appsflyer",
    "adjust/sdk",
    "mixpanel",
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
