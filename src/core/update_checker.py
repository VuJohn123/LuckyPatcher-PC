"""
Online update checker — LP-Android-style "check for updates" (version + patches).

LP Android periodically refreshes two things from the network:

  1. the app's own version (``version.json`` in this repo), and
  2. a remote custom-patch index (``patches.json`` in this repo).

This module does both with a short on-disk cache (default 12h) so a fresh launch
does not hammer the network, and a manual "Check now" can force a refresh.

Honest degradation: offline / 404 / malformed responses yield an empty result
(no new version, no new patches) rather than raising. Nothing here bypasses
server-side checks — it only *reports* availability; installing/importing reuses
the existing custom-patch download flow.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from core.github_updater import GitHubUpdater, UpdateInfo

logger = logging.getLogger(__name__)

# Remote patch index (same repo). A 404 simply means "no hosted index".
DEFAULT_PATCHES_URL = (
    "https://raw.githubusercontent.com/VuJohn123/"
    "LuckyPatcher-PC/main/patches.json"
)

# Cache lifetime: 12 hours.
_CACHE_TTL = 12 * 60 * 60


@dataclass
class OnlineCheckResult:
    new_version: UpdateInfo | None = None
    new_patches: list[dict] = field(default_factory=list)
    checked_at: float = 0.0
    from_cache: bool = False
    error: str = ""

    @property
    def has_updates(self) -> bool:
        return self.new_version is not None or bool(self.new_patches)


def _cache_path() -> Path:
    base = Path(__file__).resolve().parent.parent.parent / "workspace"
    return base / "update_check.json"


def _load_cache() -> dict | None:
    path = _cache_path()
    try:
        if not path.exists():
            return None
        if time.time() - path.stat().st_mtime > _CACHE_TTL:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _save_cache(result: OnlineCheckResult) -> None:
    path = _cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "checked_at": result.checked_at,
            "version": (
                result.new_version.version if result.new_version else ""
            ),
            "patches": result.new_patches,
        }
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except OSError as e:
        logger.debug("update_check cache save failed: %s", e)


def _fetch_patches(url: str, timeout: float) -> list[dict]:
    try:
        import requests
    except ImportError:
        return []
    try:
        resp = requests.get(
            url, timeout=timeout,
            headers={"User-Agent": "LuckyPatcher-PC-UpdateChecker/1.0"},
        )
        if resp.status_code == 404:
            return []
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:  # noqa: BLE001 - offline / malformed is non-fatal
        logger.debug("patch index fetch failed: %s", e)
        return []
    patches = data.get("patches", []) if isinstance(data, dict) else []
    return [p for p in patches if isinstance(p, dict)]


def check_online(
    force: bool = False,
    patches_url: str = DEFAULT_PATCHES_URL,
    timeout: float = 8.0,
    log_callback: Callable[[str], None] = print,
) -> OnlineCheckResult:
    """Check version + patch index. Uses a 12h cache unless ``force``."""
    if not force:
        cached = _load_cache()
        if cached is not None:
            version = cached.get("version") or ""
            new_version = None
            if version:
                from core.github_updater import _is_newer

                if _is_newer(version, GitHubUpdater().current_version):
                    new_version = UpdateInfo(version=version)
            return OnlineCheckResult(
                new_version=new_version,
                new_patches=list(cached.get("patches", [])),
                checked_at=cached.get("checked_at", 0.0),
                from_cache=True,
            )

    error = ""
    new_version = None
    try:
        new_version = GitHubUpdater(timeout=timeout).check_sync()
    except Exception as e:  # noqa: BLE001
        error = str(e)
        logger.debug("version check failed: %s", e)

    new_patches = _fetch_patches(patches_url, timeout)

    result = OnlineCheckResult(
        new_version=new_version,
        new_patches=new_patches,
        checked_at=time.time(),
        from_cache=False,
        error=error,
    )
    _save_cache(result)
    return result


__all__ = [
    "DEFAULT_PATCHES_URL",
    "OnlineCheckResult",
    "check_online",
]
