"""
App-wide offline mode — force every boolean network-check method to ``false``.

A standalone, more thorough generalisation of ``ads:offline`` (which lives
inside ``AdsBlocklistPatcher`` and stops after the first match per file). This
mode neutralises *all* boolean connectivity checks across the whole app so the
device appears offline to the app's own logic:

  - ``isOnline`` / ``isConnected`` / ``isNetworkAvailable`` ...
  - ``hasInternetConnection`` / ``isInternetAvailable`` ...
  - ``isWifiConnected`` / ``isWifiEnabled`` / ``isMobileDataEnabled`` ...

Only methods returning ``boolean`` (``)Z``) are rewritten, so an ``int`` /
``long`` helper that happens to share a name is never corrupted. Conservative &
idempotent (see ``smali_transforms``): abstract/native and annotated methods are
skipped; a second run patches 0 files.

Honest scope: this is a *client-side* connectivity gate only. It does not block
traffic at the network layer (use a firewall / ``hosts_block`` for that) and has
no effect on server-side checks.
"""
from __future__ import annotations

import logging

from patcher.ads_blocklist import OFFLINE_METHODS
from patcher.base import BasePatcher
from patcher.smali_transforms import neutralize_typed

logger = logging.getLogger(__name__)

# Extra boolean connectivity checks not already in OFFLINE_METHODS.
_EXTRA_OFFLINE_METHODS: tuple[str, ...] = (
    "isNetworkConnected",
    "isInternetConnected",
    "networkAvailable",
    "hasActiveNetwork",
    "isWifiEnabled",
    "isMobileDataEnabled",
    "isNetworkAvailableAndConnected",
)

_ALL_METHODS: tuple[str, ...] = tuple(
    dict.fromkeys(OFFLINE_METHODS + _EXTRA_OFFLINE_METHODS)
)

# (class-hint, method, return-type filter, early-return kind)
# ret "Z" restricts to boolean overloads; kind "bool" -> return false.
_TARGETS: tuple[tuple[str | None, str, str | None, str], ...] = tuple(
    (None, name, "Z", "bool") for name in _ALL_METHODS
)


class NetOfflinePatcher(BasePatcher):
    """Force boolean network-check methods to return false (app-wide)."""

    def patch(self) -> int:
        self._log_traced(
            "[*] [NetOffline] Forcing boolean network checks false "
            f"({len(_ALL_METHODS)} method names)"
        )

        def _transform(content: str, filepath: str) -> str | None:
            norm = filepath.replace("\\", "/")
            new_content, n = neutralize_typed(content, _TARGETS, norm)
            return new_content if n else None

        return self.patch_files(
            _transform,
            prefilter_keywords=_ALL_METHODS,
            label="NetOffline",
        )
