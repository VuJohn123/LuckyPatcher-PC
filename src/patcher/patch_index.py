"""
Patch index + update cache for patch.chelpus.com custom patches.

LP Android parity: before listing custom patches for an app, LP refreshes its
patch repository index and matches the loaded app's package/version against it.
This module provides that index with a disk cache (TTL) so the network is hit
lazily — only candidate detail pages are fetched, never a full crawl.

Flow:
    1. Gather candidate cards by searching chelpus for the app name + package.
    2. Enrich each candidate with its package id (Play Store link) and version
       by fetching the detail page, caching the result under a TTL.
    3. Rank the enriched candidates via :mod:`patcher.patch_matcher`.

Offline / SSRF / network failures degrade to an empty (honest) result; callers
then fall back to local files or manual URL entry.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from pathlib import Path

from patcher.patch_matcher import AppIdentity, rank_matches

logger = logging.getLogger(__name__)

# Default cache lifetime: 7 days.
_DEFAULT_TTL = 7 * 24 * 60 * 60


class PatchIndex:
    """Lazy, disk-cached index of chelpus custom patches."""

    def __init__(
        self,
        downloader=None,
        cache_dir: str | None = None,
        ttl_seconds: int = _DEFAULT_TTL,
        log_callback: Callable[[str], None] = print,
    ):
        self.log = log_callback
        self.ttl = ttl_seconds
        self.cache_dir = (
            Path(cache_dir) if cache_dir
            else Path.cwd() / "workspace" / "patch_index"
        )
        self._downloader = downloader

    # ------------------------------------------------------------------
    # internals
    # ------------------------------------------------------------------
    def _dl(self):
        if self._downloader is None:
            from patcher.custom_patch_downloader import CustomPatchDownloader
            self._downloader = CustomPatchDownloader(log_callback=self.log)
        return self._downloader

    def _cache_file(self) -> Path:
        return self.cache_dir / "details.json"

    def _load_cache(self) -> dict:
        try:
            with open(self._cache_file(), encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_cache(self, data: dict) -> None:
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            tmp = self._cache_file().with_suffix(".json.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            tmp.replace(self._cache_file())
        except OSError as e:
            logger.warning("PatchIndex cache save failed: %s", e)

    def _is_fresh(self, entry: dict, now: float) -> bool:
        ts = entry.get("ts", 0)
        return isinstance(ts, (int, float)) and (now - ts) < self.ttl

    # ------------------------------------------------------------------
    # public
    # ------------------------------------------------------------------
    def find_for_package(self, identity: AppIdentity) -> list[dict]:
        """Return patch candidates compatible with ``identity``, best first."""
        dl = self._dl()

        candidates: dict[str, dict] = {}
        for query in (identity.name, identity.package):
            query = (query or "").strip()
            if not query:
                continue
            for card in dl.search_patches(query):
                url = card.get("url")
                if url:
                    candidates.setdefault(url, card)

        if not candidates:
            self.log("[i] [PatchIndex] no candidate patches found")
            return []

        cache = self._load_cache()
        now = time.time()
        changed = False

        for url, card in candidates.items():
            if card.get("package"):
                continue
            cached = cache.get(url)
            if isinstance(cached, dict) and self._is_fresh(cached, now):
                card["package"] = cached.get("package", "")
                if not card.get("version"):
                    card["version"] = cached.get("version", "")
                continue
            detail = dl.fetch_detail(url)
            if not detail:
                continue
            card["package"] = detail.get("package", "")
            if not card.get("version"):
                card["version"] = detail.get("version", "")
            cache[url] = {
                "ts": now,
                "package": detail.get("package", ""),
                "version": detail.get("version", ""),
            }
            changed = True

        if changed:
            self._save_cache(cache)

        matches = rank_matches(identity, list(candidates.values()))
        self.log(
            f"[+] [PatchIndex] {len(matches)} compatible patch(es) "
            f"for {identity.package or identity.name}"
        )
        return matches
