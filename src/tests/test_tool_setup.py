"""Tests for core/tool_setup.py — registry, validation, download, ensure."""
from __future__ import annotations

import fnmatch
import io
import json
import zipfile

import pytest

import core.tool_setup as ts
from core.tool_setup import (
    ToolDownloadError,
    download_tool,
    ensure_tools,
    failed_tools,
    is_installed,
    latest_asset,
    missing_tools,
    tool_path,
)


def _jar_bytes() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0")
        archive.writestr("payload.bin", b"x" * 8192)
    return buffer.getvalue()


def _release(assets: list[dict]) -> bytes:
    return json.dumps({"tag_name": "v1.2.3", "assets": assets}).encode("utf-8")


# ============================================================
# Registry
# ============================================================
class TestRegistry:
    def test_expected_tools(self):
        keys = {spec.key for spec in ts.TOOL_SPECS}
        assert {
            "apktool", "smali", "baksmali", "uber-apk-signer", "bundletool",
        } <= keys

    def test_bundletool_is_optional(self):
        assert all(spec.key != "bundletool" for spec in ts.ESSENTIAL_SPECS)
        assert "bundletool" in {spec.key for spec in ts.TOOL_SPECS}

    def test_asset_patterns_match_official_names(self):
        samples = {
            "apktool": "apktool_2.11.1.jar",
            "smali": "smali-3.0.9.jar",
            "baksmali": "baksmali-3.0.9.jar",
            "uber-apk-signer": "uber-apk-signer-1.3.0.jar",
            "bundletool": "bundletool-all-1.17.2.jar",
        }
        for spec in ts.TOOL_SPECS:
            name = samples[spec.key]
            assert any(
                fnmatch.fnmatch(name.lower(), pattern.lower())
                for pattern in spec.asset_patterns
            ), spec.key


# ============================================================
# is_installed / missing_tools
# ============================================================
class TestInstalled:
    def test_missing(self, tmp_path):
        spec = ts.SPECS_BY_KEY["apktool"]
        assert not is_installed(spec, tmp_path)
        # include_optional defaults True → bundletool is reported too.
        assert [s.key for s in missing_tools(tmp_path)] == [
            s.key for s in ts.TOOL_SPECS
        ]
        # ...but only essential tools count as hard failures.
        assert [s.key for s in missing_tools(tmp_path, include_optional=False)] \
            == [s.key for s in ts.ESSENTIAL_SPECS]

    def test_present(self, tmp_path):
        for spec in ts.TOOL_SPECS:
            path = tool_path(spec.key, tmp_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x" * 10000)
        assert is_installed(ts.SPECS_BY_KEY["apktool"], tmp_path)
        assert missing_tools(tmp_path) == []

    def test_too_small_is_missing(self, tmp_path):
        path = tool_path("apktool", tmp_path)
        path.parent.mkdir(parents=True)
        path.write_bytes(b"PK")
        assert not is_installed(ts.SPECS_BY_KEY["apktool"], tmp_path)


# ============================================================
# latest_asset
# ============================================================
class TestLatestAsset:
    def test_picks_matching_asset(self, monkeypatch):
        spec = ts.SPECS_BY_KEY["smali"]
        payload = _release([
            {"name": "baksmali-3.0.9.jar",
             "browser_download_url": "u/baksmali"},
            {"name": "smali-3.0.9.jar",
             "browser_download_url": "u/smali"},
        ])
        monkeypatch.setattr(ts, "_http_get", lambda url, timeout: payload)
        assert latest_asset(spec) == ("u/smali", "smali-3.0.9.jar")

    def test_no_match_raises(self, monkeypatch):
        spec = ts.SPECS_BY_KEY["apktool"]
        monkeypatch.setattr(
            ts, "_http_get", lambda url, timeout: _release([]),
        )
        with pytest.raises(ToolDownloadError, match="no asset"):
            latest_asset(spec)

    def test_picks_highest_version(self, monkeypatch):
        """Among several matching assets, the newest version wins (regression:
        an older asset listed first used to be downloaded)."""
        spec = ts.SPECS_BY_KEY["smali"]
        payload = _release([
            {"name": "smali-2.5.2.jar", "browser_download_url": "u/old"},
            {"name": "smali-3.0.9.jar", "browser_download_url": "u/new"},
            {"name": "smali-3.0.6.jar", "browser_download_url": "u/mid"},
        ])
        monkeypatch.setattr(ts, "_http_get", lambda url, timeout: payload)
        assert latest_asset(spec) == ("u/new", "smali-3.0.9.jar")

    def test_smali_has_no_stale_fallback(self):
        """The pinned 2.5.2 bitbucket fallback was removed; smali/baksmali now
        resolve the latest GitHub release."""
        for key in ("smali", "baksmali"):
            assert not ts.SPECS_BY_KEY[key].fallback_urls


# ============================================================
# adb (platform-tools)
# ============================================================
class TestAdb:
    def test_url_for_current_platform(self):
        url = ts.adb_url()
        # Any supported test platform returns a Google platform-tools zip.
        assert url is None or url.startswith(
            "https://dl.google.com/android/repository/platform-tools"
        )

    def test_path_uses_platform_binary_name(self):
        name = ts.adb_path().name
        assert name in ("adb", "adb.exe")

    def test_not_installed_when_missing(self, tmp_path):
        assert not ts.is_adb_installed(tmp_path)

    def test_ensure_adb_extracts_binary(self, tmp_path, monkeypatch):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(
                "platform-tools/adb.exe", b"MZ" + b"\x00" * 4096,
            )
            archive.writestr("platform-tools/other.txt", b"hi")
        payload = buffer.getvalue()

        monkeypatch.setattr(ts, "adb_url", lambda: "https://example/pt.zip")
        monkeypatch.setattr(ts, "_http_get", lambda url, timeout: payload)
        # Force the windows binary name regardless of host OS.
        monkeypatch.setattr(ts, "_ADB_BINARY_NAME", {
            "win32": "adb.exe", "linux": "adb", "darwin": "adb",
        })
        monkeypatch.setattr(ts.sys, "platform", "win32")

        assert ts.ensure_adb(tmp_path) is True
        assert ts.is_adb_installed(tmp_path)
        assert ts.adb_path(tmp_path).read_bytes().startswith(b"MZ")

    def test_ensure_adb_skips_when_present(self, tmp_path, monkeypatch):
        dest = ts.adb_path(tmp_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"x" * 5000)
        # No network call should happen.
        monkeypatch.setattr(
            ts, "_http_get",
            lambda *a, **k: (_ for _ in ()).throw(AssertionError("no net")),
        )
        assert ts.ensure_adb(tmp_path) is True


# ============================================================
# download_tool
# ============================================================
class TestDownload:
    def test_writes_valid_jar(self, tmp_path, monkeypatch):
        spec = ts.SPECS_BY_KEY["apktool"]
        jar = _jar_bytes()
        monkeypatch.setattr(
            ts, "latest_asset",
            lambda spec, timeout: ("u", "apktool_2.11.1.jar"),
        )
        monkeypatch.setattr(ts, "_http_get", lambda url, timeout: jar)
        path = download_tool(spec, tmp_path)
        assert path == tmp_path / "bin" / "apktool.jar"
        assert path.read_bytes() == jar
        assert not (tmp_path / "bin" / "apktool.jar.part").exists()

    def test_rejects_non_zip(self, tmp_path, monkeypatch):
        spec = ts.SPECS_BY_KEY["apktool"]
        monkeypatch.setattr(
            ts, "latest_asset",
            lambda spec, timeout: ("u", "apktool_2.11.1.jar"),
        )
        monkeypatch.setattr(
            ts, "_http_get",
            lambda url, timeout: b"<html>" + b"x" * 10000,
        )
        with pytest.raises(ToolDownloadError, match="not a JAR"):
            download_tool(spec, tmp_path)

    def test_rejects_small(self, tmp_path, monkeypatch):
        spec = ts.SPECS_BY_KEY["apktool"]
        monkeypatch.setattr(
            ts, "latest_asset",
            lambda spec, timeout: ("u", "apktool_2.11.1.jar"),
        )
        monkeypatch.setattr(
            ts, "_http_get", lambda url, timeout: b"PK\x03\x04",
        )
        with pytest.raises(ToolDownloadError, match="too small"):
            download_tool(spec, tmp_path)


# ============================================================
# ensure_tools
# ============================================================
class TestEnsure:
    def test_offline_reports_missing(self, tmp_path):
        result = ensure_tools(tmp_path, allow_download=False)
        # bundletool is auto-attempted (include_optional default True).
        assert set(result) == {spec.key for spec in ts.TOOL_SPECS}
        assert set(result.values()) == {"missing"}
        # Only essential tools are hard failures.
        assert set(failed_tools(result)) == {
            spec.key for spec in ts.ESSENTIAL_SPECS
        }
        assert set(ts.failed_optional_tools(result)) == {"bundletool"}

    def test_downloads_missing_only(self, tmp_path, monkeypatch):
        calls: list[str] = []

        def fake_download(spec, tools_dir=None, timeout=120.0, log=None):
            calls.append(spec.key)
            path = tool_path(spec.key, tools_dir)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(_jar_bytes() * 100)
            return path

        monkeypatch.setattr(ts, "download_tool", fake_download)
        installed = tool_path("apktool", tmp_path)
        installed.parent.mkdir(parents=True)
        installed.write_bytes(b"x" * 10000)

        result = ensure_tools(tmp_path)
        assert result["apktool"] == "ok"
        assert "apktool" not in calls
        assert set(calls) == {
            spec.key for spec in ts.TOOL_SPECS if spec.key != "apktool"
        }

    def test_bundletool_failure_is_non_fatal(self, tmp_path, monkeypatch):
        def fake_download(spec, tools_dir=None, timeout=120.0, log=None):
            if spec.key == "bundletool":
                raise ToolDownloadError("no network")
            path = tool_path(spec.key, tools_dir)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(_jar_bytes() * 100)
            return path

        monkeypatch.setattr(ts, "download_tool", fake_download)
        result = ensure_tools(tmp_path)
        assert result["bundletool"] == "failed"
        # Essential tools all installed → no hard failure.
        assert failed_tools(result) == []
        assert ts.failed_optional_tools(result) == ["bundletool"]

    def test_failure_recorded(self, tmp_path, monkeypatch):
        def boom(spec, tools_dir=None, timeout=120.0, log=None):
            raise ToolDownloadError("network down")

        monkeypatch.setattr(ts, "download_tool", boom)
        result = ensure_tools(tmp_path)
        assert set(result.values()) == {"failed"}
        assert failed_tools(result)
