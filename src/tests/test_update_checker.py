"""Tests for core.update_checker — online version + patch check (Issue #5)."""
from __future__ import annotations

from unittest.mock import patch

from core import update_checker
from core.github_updater import UpdateInfo


def _reset_cache(tmp_path, monkeypatch):
    """Point the on-disk cache at a temp file so tests don't touch workspace/."""
    cache = tmp_path / "update_check.json"
    monkeypatch.setattr(update_checker, "_cache_path", lambda: cache)
    return cache


class TestCheckOnline:
    def test_reports_new_version_and_patches(self, tmp_path, monkeypatch):
        _reset_cache(tmp_path, monkeypatch)
        info = UpdateInfo(version="9.9.9")
        with patch.object(update_checker.GitHubUpdater, "check_sync", return_value=info), \
             patch.object(update_checker, "_fetch_patches", return_value=[{"name": "p1"}]):
            result = update_checker.check_online(force=True)
        assert result.new_version is not None
        assert result.new_version.version == "9.9.9"
        assert result.new_patches == [{"name": "p1"}]
        assert result.has_updates is True
        assert result.from_cache is False

    def test_up_to_date(self, tmp_path, monkeypatch):
        _reset_cache(tmp_path, monkeypatch)
        with patch.object(update_checker.GitHubUpdater, "check_sync", return_value=None), \
             patch.object(update_checker, "_fetch_patches", return_value=[]):
            result = update_checker.check_online(force=True)
        assert result.has_updates is False
        assert result.new_version is None

    def test_cache_round_trip(self, tmp_path, monkeypatch):
        cache = _reset_cache(tmp_path, monkeypatch)
        info = UpdateInfo(version="9.9.9")
        with patch.object(update_checker.GitHubUpdater, "check_sync", return_value=info), \
             patch.object(update_checker, "_fetch_patches", return_value=[{"name": "p1"}]):
            update_checker.check_online(force=True)
        assert cache.exists()

        # Second call (not forced) must use the cache and NOT hit the network.
        with patch.object(update_checker.GitHubUpdater, "check_sync", side_effect=AssertionError("network!")), \
             patch.object(update_checker, "_fetch_patches", side_effect=AssertionError("network!")):
            cached = update_checker.check_online(force=False)
        assert cached.from_cache is True
        assert cached.new_version is not None
        assert cached.new_version.version == "9.9.9"
        assert cached.new_patches == [{"name": "p1"}]

    def test_error_is_captured_not_raised(self, tmp_path, monkeypatch):
        _reset_cache(tmp_path, monkeypatch)
        with patch.object(update_checker.GitHubUpdater, "check_sync", side_effect=RuntimeError("boom")), \
             patch.object(update_checker, "_fetch_patches", return_value=[]):
            result = update_checker.check_online(force=True)
        assert result.error == "boom"
        assert result.has_updates is False
