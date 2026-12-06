"""
Force-update disabler — neutralize "update required" version gates.

Apps that refuse to run on an "outdated" build call a version check and show a
blocking dialog. This patcher forces the gate open:

  - boolean gates ``isUpdateRequired`` / ``isForceUpdate`` / ``needsUpdate``,
    ``isOutdated`` -> ``return false``
  - ``checkForUpdate`` / ``checkUpdate`` (void) -> ``return-void``
  - ``compareVersions`` (int) -> ``return 0`` ("up to date")

Conservative & idempotent (abstract/native/annotated methods skipped; second
run = 0). Pattern-based: an app using an unusual method name may not match.
"""
from __future__ import annotations

import logging

from patcher.base import BasePatcher
from patcher.smali_transforms import neutralize

logger = logging.getLogger(__name__)

# (class-hint, method, return-kind)
_TARGETS: tuple[tuple[str | None, str, str], ...] = (
    (None, "isUpdateRequired", "bool"),
    (None, "isForceUpdate", "bool"),
    (None, "needsUpdate", "bool"),
    (None, "isOutdated", "bool"),
    (None, "isUpdateAvailable", "bool"),
    (None, "isUpdateNeeded", "bool"),
    (None, "mustUpdate", "bool"),
    (None, "checkForUpdate", "void"),
    (None, "checkUpdate", "void"),
    (None, "compareVersions", "int"),
    # Google Play in-app updates (com.google.android.play.core.appupdate)
    ("com/google/android/play/core/appupdate", "isUpdateAvailable", "bool"),
    ("com/google/android/play/core/appupdate", "checkForUpdate", "void"),
    ("com/google/android/play/core/appupdate", "requestUpdate", "void"),
    ("com/google/android/play/core/appupdate", "requestUpdateFlow", "void"),
    ("com/google/android/play/core/appupdate", "completeUpdate", "void"),
    # Extra version-gate names
    (None, "isNewVersionAvailable", "bool"),
    (None, "isAppOutdated", "bool"),
    (None, "shouldForceUpdate", "bool"),
    (None, "updateRequired", "bool"),
    (None, "checkVersion", "void"),
)

_KEYWORDS = (
    "isUpdateRequired",
    "isForceUpdate",
    "needsUpdate",
    "isOutdated",
    "isUpdateAvailable",
    "isUpdateNeeded",
    "mustUpdate",
    "checkForUpdate",
    "checkUpdate",
    "compareVersions",
    "forceUpdate",
    "updateRequired",
    "appupdate",
    "isNewVersionAvailable",
    "isAppOutdated",
    "shouldForceUpdate",
    "requestUpdateFlow",
    "completeUpdate",
)


class ForceUpdatePatcher(BasePatcher):
    """Force version-gate checks to report "up to date" (idempotent)."""

    def patch(self) -> int:
        self._log_traced(
            "[*] [ForceUpdate] Neutralizing update-required version gates"
        )

        def _transform(content: str, filepath: str) -> str | None:
            norm = filepath.replace("\\", "/")
            new_content, n = neutralize(content, _TARGETS, norm)
            return new_content if n else None

        return self.patch_files(
            _transform,
            prefilter_keywords=_KEYWORDS,
            label="ForceUpdate",
        )
