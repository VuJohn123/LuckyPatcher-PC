"""Test CustomPatchDownloader.fetch_detail — package/version extraction."""
from unittest.mock import MagicMock, patch

import requests

from patcher.custom_patch_downloader import CustomPatchDownloader

_DETAIL = """
<html><body>
<a href="https://play.google.com/store/apps/details?id=com.picastory.ins.editor">
  Play Store</a>
<span class="app_version">2.36.10119</span>
</body></html>
"""


def _make(tmp_path):
    return CustomPatchDownloader(
        download_dir=str(tmp_path), log_callback=lambda *_: None
    )


def _resp(text="", status=200):
    r = MagicMock()
    r.status_code = status
    r.text = text
    r.raise_for_status.return_value = None
    return r


def test_parse_detail_extracts_package_and_version():
    out = CustomPatchDownloader._parse_detail(_DETAIL)
    assert out["package"] == "com.picastory.ins.editor"
    assert out["version"] == "2.36.10119"


def test_parse_detail_market_scheme():
    html = 'market://details?id=com.foo.bar'
    assert CustomPatchDownloader._parse_detail(html)["package"] == "com.foo.bar"


def test_parse_detail_version_regex_fallback():
    html = "<p>App Version: 4.5.6</p>"
    assert CustomPatchDownloader._parse_detail(html)["version"] == "4.5.6"


def test_parse_detail_missing_fields_are_empty():
    out = CustomPatchDownloader._parse_detail("<html></html>")
    assert out == {"package": "", "version": ""}


def test_parse_detail_non_string_safe():
    out = CustomPatchDownloader._parse_detail(None)  # type: ignore[arg-type]
    assert out["package"] == ""


def test_fetch_detail_uses_session(tmp_path):
    dl = _make(tmp_path)
    url = "https://patch.chelpus.com/custom-patch-for-x/1.0"
    with patch.object(dl.session, "get", return_value=_resp(text=_DETAIL)):
        out = dl.fetch_detail(url)
    assert out["package"] == "com.picastory.ins.editor"


def test_fetch_detail_network_error_returns_none(tmp_path):
    dl = _make(tmp_path)
    url = "https://patch.chelpus.com/custom-patch-for-x/1.0"
    with patch.object(dl.session, "get", side_effect=requests.Timeout("t")):
        assert dl.fetch_detail(url) is None


def test_fetch_detail_blocks_non_https(tmp_path):
    dl = _make(tmp_path)
    assert dl.fetch_detail("http://patch.chelpus.com/x") is None
