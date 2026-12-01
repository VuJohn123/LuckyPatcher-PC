"""Tests for APK search, package resolution, and download URLs."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from core.apk_downloader import APKDownloader, _extract_package

PLAY_HTML = """
<html><body>
<a href="/store/apps/details?id=com.whatsapp" aria-label="WhatsApp"
   class="Qfxief"></a>
<div class="Y4A2mc"><div><img
   src="https://play-lh.googleusercontent.com/whatsapp=s64-rw"></div></div>
<a href="/store/apps/details?id=com.whatsapp.w4b"
   aria-label="WhatsApp Business" class="Qfxief"></a>
<div class="Y4A2mc"><div><img
   src="https://play-lh.googleusercontent.com/business=s64-rw"></div></div>
<a href="/store/apps/details?id=com.whatsapp" aria-label="WhatsApp"
   class="Qfxief"></a>
<div class="Y4A2mc"><div><img
   src="https://play-lh.googleusercontent.com/whatsapp=s64-rw"></div></div>
</body></html>
"""

PLAY_HTML_CLASS_FIRST = """
<html><body>
<a class="Si6A0c Gy4nib"
   href="/store/apps/details?id=org.telegram.messenger" jslog="track">
  <div><img
     src="https://play-lh.googleusercontent.com/telegram=s64-rw"></div>
  <div><span class="DdYX5">Telegram</span></div>
</a>
</body></html>
"""

FDROID_HTML = """
<html><body>
<a class="package-header"
   href="https://f-droid.org/en/packages/org.wikipedia">
  <img class="package-icon"
       src="https://f-droid.org/repo/org.wikipedia/icon.png" />
  <div class="package-info">
    <h4 class="package-name">
      Wikipedia
    </h4>
  </div>
</a>
<a class="package-header"
   href="https://f-droid.org/en/packages/org.kiwix.kiwixmobile.standalone">
  <img class="package-icon"
       src="https://f-droid.org/repo/org.kiwix/icon.png" />
  <div class="package-info">
    <h4 class="package-name">
      Kiwix
    </h4>
  </div>
</a>
</body></html>
"""

PLAY_DETAILS_HTML = """
<html><head>
<meta property="og:title" content="WhatsApp - Apps on Google Play">
<meta name="description" property="og:description"
      content="Simple. Reliable. Private.">
<meta property="og:image"
      content="https://play-lh.googleusercontent.com/whatsapp=s0">
<div class="wVqUob"><div class="ClM7O">10B+</div>
<div class="g1rdde">Downloads</div></div>
<script>
{"author":{"@type":"Person","name":"WhatsApp LLC"},
 "ratingValue":"4.634071350097656","ratingCount":"248,894,382"}
</script>
</head></html>
"""


def _response(text: str = "", status: int = 200, headers=None):
    resp = MagicMock()
    resp.text = text
    resp.status_code = status
    resp.headers = headers or {}
    resp.raise_for_status.return_value = None
    return resp


def _downloader(tmp_path, response=None):
    dl = APKDownloader(
        download_dir=str(tmp_path), log_callback=lambda *a: None
    )
    dl.session = MagicMock()
    if response is not None:
        dl.session.get.return_value = response
    return dl


# ============================================================
# _extract_package
# ============================================================
class TestExtractPackage:
    def test_plain_package(self):
        assert _extract_package("com.example.app") == "com.example.app"

    def test_play_url(self):
        url = (
            "https://play.google.com/store/apps/details"
            "?id=com.example.app&hl=en"
        )
        assert _extract_package(url) == "com.example.app"

    def test_play_url_without_scheme(self):
        url = "play.google.com/store/apps/details?id=com.example.app"
        assert _extract_package(url) == "com.example.app"

    def test_fdroid_url(self):
        url = "https://f-droid.org/en/packages/org.wikipedia/"
        assert _extract_package(url) == "org.wikipedia"

    def test_app_name_returns_none(self):
        assert _extract_package("whatsapp") is None

    def test_empty_returns_none(self):
        assert _extract_package("") is None
        assert _extract_package("   ") is None

    def test_invalid_package_returns_none(self):
        assert _extract_package("not a package") is None


# ============================================================
# Google Play search
# ============================================================
class TestPlaySearch:
    def test_parses_cards(self, tmp_path):
        dl = _downloader(tmp_path, _response(PLAY_HTML))
        results = dl.search_google_play("whatsapp")

        assert [r["package"] for r in results] == [
            "com.whatsapp", "com.whatsapp.w4b",
        ]
        assert results[0]["title"] == "WhatsApp"
        assert results[0]["icon"].endswith("whatsapp=s64-rw")
        assert results[0]["source"] == "play"

    def test_deduplicates_packages(self, tmp_path):
        dl = _downloader(tmp_path, _response(PLAY_HTML))
        results = dl.search_google_play("whatsapp")
        assert len(results) == 2

    def test_parses_class_before_href_card(self, tmp_path):
        dl = _downloader(tmp_path, _response(PLAY_HTML_CLASS_FIRST))
        results = dl.search_google_play("telegram")

        assert results[0]["package"] == "org.telegram.messenger"
        assert results[0]["title"] == "Telegram"
        assert results[0]["icon"].endswith("telegram=s64-rw")

    def test_respects_limit(self, tmp_path):
        dl = _downloader(tmp_path, _response(PLAY_HTML))
        assert len(dl.search_google_play("whatsapp", limit=1)) == 1

    def test_empty_query_skips_network(self, tmp_path):
        dl = _downloader(tmp_path)
        assert dl.search_google_play("") == []
        dl.session.get.assert_not_called()

    def test_network_error_returns_empty(self, tmp_path):
        dl = _downloader(tmp_path)
        dl.session.get.side_effect = requests.RequestException("boom")
        assert dl.search_google_play("whatsapp") == []

    def test_uses_store_search_params(self, tmp_path):
        dl = _downloader(tmp_path, _response(PLAY_HTML))
        dl.search_google_play("whatsapp")
        _, kwargs = dl.session.get.call_args
        assert kwargs["params"]["q"] == "whatsapp"
        assert kwargs["params"]["c"] == "apps"


# ============================================================
# F-Droid search
# ============================================================
class TestFdroidSearch:
    def test_parses_cards(self, tmp_path):
        dl = _downloader(tmp_path, _response(FDROID_HTML))
        results = dl.search_fdroid("wikipedia")

        assert [r["package"] for r in results] == [
            "org.wikipedia",
            "org.kiwix.kiwixmobile.standalone",
        ]
        assert results[0]["title"] == "Wikipedia"
        assert results[0]["source"] == "fdroid"

    def test_network_error_returns_empty(self, tmp_path):
        dl = _downloader(tmp_path)
        dl.session.get.side_effect = requests.RequestException("boom")
        assert dl.search_fdroid("wikipedia") == []


# ============================================================
# resolve_package
# ============================================================
class TestResolvePackage:
    def test_package_passthrough_skips_search(self, tmp_path):
        dl = _downloader(tmp_path)
        with patch.object(dl, "search_apps") as search:
            assert dl.resolve_package("com.example.app") == "com.example.app"
        search.assert_not_called()

    def test_play_url_passthrough(self, tmp_path):
        dl = _downloader(tmp_path)
        url = "https://play.google.com/store/apps/details?id=com.example.app"
        assert dl.resolve_package(url) == "com.example.app"

    def test_name_uses_first_result(self, tmp_path):
        dl = _downloader(tmp_path)
        with patch.object(
            dl, "search_apps",
            return_value=[{"package": "com.example.app"}],
        ) as search:
            assert dl.resolve_package("example") == "com.example.app"
        search.assert_called_once_with("example", source="play", limit=1)

    def test_name_with_no_results(self, tmp_path):
        dl = _downloader(tmp_path)
        with patch.object(dl, "search_apps", return_value=[]):
            assert dl.resolve_package("nothing") is None


# ============================================================
# APKPure URL construction
# ============================================================
class TestApkpureUrls:
    def test_apk_url(self, tmp_path):
        dl = _downloader(tmp_path)
        with patch.object(dl, "_download", return_value="ok") as download:
            assert dl.download_from_apkpure("com.example.app") == "ok"
        url = download.call_args.args[0]
        assert url == (
            "https://d.apkpure.com/b/APK/com.example.app?version=latest"
        )

    def test_xapk_url(self, tmp_path):
        dl = _downloader(tmp_path)
        with patch.object(dl, "_download", return_value="ok") as download:
            dl.download_from_apkpure("com.example.app", kind="xapk")
        url = download.call_args.args[0]
        assert url == (
            "https://d.apkpure.com/b/XAPK/com.example.app?version=latest"
        )
        assert download.call_args.kwargs["fallback_name"] == (
            "com.example.app_apkpure.xapk"
        )

    def test_invalid_package_rejected(self, tmp_path):
        dl = _downloader(tmp_path)
        with patch.object(dl, "_download") as download:
            assert dl.download_from_apkpure("../../evil") is None
        download.assert_not_called()


# ============================================================
# F-Droid download URL construction
# ============================================================
class TestFdroidDownload:
    def test_builds_repo_url(self, tmp_path):
        api = _response()
        api.json.return_value = {
            "packageName": "com.example.app",
            "suggestedVersionCode": 123,
            "packages": [{"versionName": "1.2.3", "versionCode": 123}],
        }
        dl = _downloader(tmp_path, api)
        with patch.object(dl, "_download", return_value="ok") as download:
            assert dl.download_from_fdroid("com.example.app") == "ok"
        url = download.call_args.args[0]
        assert url == (
            "https://f-droid.org/repo/com.example.app_123.apk"
        )
        assert download.call_args.kwargs["fallback_name"] == (
            "com.example.app_1.2.3.apk"
        )

    def test_missing_version_returns_none(self, tmp_path):
        api = _response()
        api.json.return_value = {
            "packageName": "com.example.app",
            "packages": [],
        }
        dl = _downloader(tmp_path, api)
        with patch.object(dl, "_download") as download:
            assert dl.download_from_fdroid("com.example.app") is None
        download.assert_not_called()


# ============================================================
# Archive validation
# ============================================================
class TestDownloadValidation:
    def test_rejects_html_content_type(self, tmp_path):
        dl = _downloader(tmp_path)
        resp = _response(headers={"Content-Type": "text/html; charset=utf-8"})
        resp.iter_content.return_value = iter([b"<html>error</html>"])
        dl.session.get.return_value = resp

        out = tmp_path / "app.apk"
        assert dl._download(
            "https://example.com/app.apk", str(out), expect_archive=True
        ) is None
        assert not out.exists()

    def test_rejects_non_archive_payload(self, tmp_path):
        dl = _downloader(tmp_path)
        resp = _response(headers={"Content-Type": "application/octet-stream"})
        resp.iter_content.return_value = iter([b"<html>error</html>"])
        dl.session.get.return_value = resp

        out = tmp_path / "app.apk"
        assert dl._download(
            "https://example.com/app.apk", str(out), expect_archive=True
        ) is None
        assert not out.exists()

    def test_accepts_zip_payload(self, tmp_path):
        dl = _downloader(tmp_path)
        resp = _response(headers={"Content-Type": "application/octet-stream"})
        resp.iter_content.return_value = iter([b"PK\x03\x04payload"])
        dl.session.get.return_value = resp

        out = tmp_path / "app.apk"
        assert dl._download(
            "https://example.com/app.apk", str(out), expect_archive=True
        ) == str(out)
        assert out.read_bytes().startswith(b"PK\x03\x04")

    def test_uses_server_filename(self, tmp_path):
        dl = _downloader(tmp_path)
        resp = _response(headers={
            "Content-Type": "application/octet-stream",
            "Content-Disposition": 'attachment; filename="My App.xapk"',
        })
        resp.iter_content.return_value = iter([b"PK\x03\x04payload"])
        dl.session.get.return_value = resp

        result = dl._download(
            "https://example.com/download", None, expect_archive=True
        )
        assert result is not None
        assert result.endswith("My_App.xapk")

    def test_uses_fallback_name(self, tmp_path):
        dl = _downloader(tmp_path)
        resp = _response(headers={"Content-Type": "application/octet-stream"})
        resp.iter_content.return_value = iter([b"PK\x03\x04payload"])
        dl.session.get.return_value = resp

        result = dl._download(
            "https://example.com/",
            None,
            fallback_name="com.example_apkpure.apk",
            expect_archive=True,
        )
        assert result is not None
        assert result.endswith("com.example_apkpure.apk")

    def test_fallback_replaces_extensionless_url_name(self, tmp_path):
        dl = _downloader(tmp_path)
        resp = _response(headers={"Content-Type": "application/octet-stream"})
        resp.iter_content.return_value = iter([b"PK\x03\x04payload"])
        dl.session.get.return_value = resp

        result = dl._download(
            "https://d.apkpure.com/b/XAPK/com.example.app?version=latest",
            None,
            fallback_name="com.example.app_apkpure.xapk",
            expect_archive=True,
        )
        assert result is not None
        assert result.endswith("com.example.app_apkpure.xapk")


# ============================================================
# Play Store info HTML
# ============================================================
class TestPlayInfoHtml:
    def test_parses_meta(self, tmp_path):
        dl = _downloader(tmp_path, _response(PLAY_DETAILS_HTML))
        info = dl.get_play_app_info_html("com.whatsapp")

        assert info is not None
        assert info["title"] == "WhatsApp"
        assert info["developer"] == "WhatsApp LLC"
        assert info["description"] == "Simple. Reliable. Private."
        assert info["score"] == pytest.approx(4.634071350097656)
        assert info["installs"] == "10B+"

    def test_missing_title_returns_none(self, tmp_path):
        dl = _downloader(tmp_path, _response("<html></html>"))
        assert dl.get_play_app_info_html("com.example.app") is None

    def test_network_error_returns_none(self, tmp_path):
        dl = _downloader(tmp_path)
        dl.session.get.side_effect = requests.RequestException("boom")
        assert dl.get_play_app_info_html("com.example.app") is None


# ============================================================
# get_app_info fallback
# ============================================================
class TestGetAppInfo:
    def test_scraper_result_used(self, tmp_path):
        dl = _downloader(tmp_path)
        with (
            patch.object(
                dl, "get_google_play_app_info",
                return_value={"title": "Scraper"},
            ),
            patch.object(dl, "get_play_app_info_html") as html_info,
        ):
            assert dl.get_app_info("com.example.app")["title"] == "Scraper"
        html_info.assert_not_called()

    def test_falls_back_to_html(self, tmp_path):
        dl = _downloader(tmp_path)
        with (
            patch.object(
                dl, "get_google_play_app_info", return_value=None,
            ),
            patch.object(
                dl, "get_play_app_info_html",
                return_value={"title": "HTML"},
            ),
        ):
            assert dl.get_app_info("com.example.app")["title"] == "HTML"

    def test_fdroid_source(self, tmp_path):
        dl = _downloader(tmp_path)
        with (
            patch.object(
                dl, "get_fdroid_app_info",
                return_value={"title": "F-Droid"},
            ) as fdroid_info,
            patch.object(dl, "get_google_play_app_info") as play_info,
        ):
            assert dl.get_app_info("com.example.app", source="fdroid")[
                "title"
            ] == "F-Droid"
        fdroid_info.assert_called_once_with("com.example.app")
        play_info.assert_not_called()
