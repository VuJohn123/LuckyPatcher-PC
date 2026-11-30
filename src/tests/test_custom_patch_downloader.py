"""Test CustomPatchDownloader — real chelpus flow (mocked network)."""
from unittest.mock import MagicMock, patch

import requests

from patcher.custom_patch_downloader import CustomPatchDownloader

# A trimmed chelpus search/list page with two patch cards.
_LIST_HTML = """
<html><body>
<a href="https://patch.chelpus.com/custom-patch-for-subway-surfers/3.26.2">
  <div class="card"><span class="app_card_stm">ModderX</span>
  <p class="app-title">Subway Surfers</p>
  <p class="app-info">Unlimited coins</p>
  <img src="https://patch.chelpus.com/public/images/subway.jpg"/>
  <span class="app_version">3.26.2</span></div>
</a>
<a href="/custom-patch-for-moony/6.6">
  <div class="card"><span class="app_card_stm">SOMAN</span>
  <p class="app-title">MOONY</p>
  <p class="app-info">PRO unlocked</p>
  <span class="app_version">6.6</span></div>
</a>
</body></html>
"""

_DETAIL_HTML = """
<html><body>
<script>
  document.getElementById("myDwnldButton").onclick = function() {
    var optionIds = "TOKEN123";
    window.location = 'https://patch.chelpus.com/download/' + optionIds;
  };
</script>
</body></html>
"""


def _make(tmp_path):
    return CustomPatchDownloader(
        download_dir=str(tmp_path), log_callback=lambda *_: None
    )


def _resp(text="", content=b"", status=200):
    r = MagicMock()
    r.status_code = status
    r.text = text
    r.content = content
    r.headers = {"content-length": str(len(content))}
    r.raise_for_status.return_value = None
    return r


# ============================================================
# init
# ============================================================
def test_init_creates_dir(tmp_path):
    dl = _make(tmp_path)
    import os
    assert os.path.isdir(dl.download_dir)


# ============================================================
# search / list parsing
# ============================================================
def test_search_parses_cards(tmp_path):
    dl = _make(tmp_path)
    with patch.object(dl.session, "get", return_value=_resp(text=_LIST_HTML)):
        results = dl.search_patches("subway")
    assert len(results) == 2
    assert results[0]["name"] == "Subway Surfers"
    assert results[0]["author"] == "ModderX"
    assert results[0]["version"] == "3.26.2"
    assert results[0]["url"].endswith("/custom-patch-for-subway-surfers/3.26.2")


def test_search_relative_url_absolutized(tmp_path):
    dl = _make(tmp_path)
    with patch.object(dl.session, "get", return_value=_resp(text=_LIST_HTML)):
        results = dl.search_patches("moony")
    assert results[1]["url"].startswith("https://patch.chelpus.com/")


def test_list_popular_uses_latest(tmp_path):
    dl = _make(tmp_path)
    with patch.object(dl.session, "get", return_value=_resp(text=_LIST_HTML)) as g:
        dl.list_popular_patches()
    assert "/latest" in g.call_args[0][0]


def test_list_latest_paginates(tmp_path):
    dl = _make(tmp_path)
    with patch.object(dl.session, "get", return_value=_resp(text=_LIST_HTML)) as g:
        dl.list_latest(page=3)
    assert "page=3" in g.call_args[0][0]


def test_search_network_error_returns_empty(tmp_path):
    dl = _make(tmp_path)
    with patch.object(dl.session, "get", side_effect=requests.Timeout("t")):
        assert dl.search_patches("x") == []


def test_search_blocks_non_https(tmp_path):
    dl = _make(tmp_path)
    # _fetch_cards guards via validate_url; http search URL is rejected.
    assert dl._fetch_cards("http://patch.chelpus.com/latest", "x") == []


def test_parse_cards_non_string_safe():
    assert CustomPatchDownloader._parse_cards(None) == []  # type: ignore[arg-type]


# ============================================================
# download_patch (token flow)
# ============================================================
def test_download_by_name_full_flow(tmp_path):
    dl = _make(tmp_path)
    # 1) search -> 2) detail -> 3) download (HEAD mocked separately)
    responses = [
        _resp(text=_LIST_HTML),       # search
        _resp(text=_DETAIL_HTML),     # detail page (token)
        _resp(content=b"PATCHDATA"),  # GET download
    ]
    with patch.object(dl.session, "get", side_effect=responses), \
         patch.object(dl.session, "head", return_value=_resp(content=b"PATCHDATA")):
        out = dl.download_patch("subway")
    assert out is not None
    from pathlib import Path
    assert Path(out).read_bytes() == b"PATCHDATA"
    assert out.endswith("subway-surfers.txt")


def test_download_by_detail_url(tmp_path):
    dl = _make(tmp_path)
    url = "https://patch.chelpus.com/custom-patch-for-moony/6.6"
    responses = [_resp(text=_DETAIL_HTML), _resp(content=b"XYZ")]
    with patch.object(dl.session, "get", side_effect=responses), \
         patch.object(dl.session, "head", return_value=_resp(content=b"XYZ")):
        out = dl.download_patch(url)
    assert out is not None
    assert out.endswith("moony.txt")


def test_download_no_results_returns_none(tmp_path):
    dl = _make(tmp_path)
    with patch.object(dl.session, "get", return_value=_resp(text="<html></html>")):
        assert dl.download_patch("nonexistent") is None


def test_download_token_missing_returns_none(tmp_path):
    dl = _make(tmp_path)
    responses = [_resp(text=_LIST_HTML), _resp(text="<html>no token</html>")]
    with patch.object(dl.session, "get", side_effect=responses):
        assert dl.download_patch("subway") is None


def test_download_http_error_returns_none(tmp_path):
    dl = _make(tmp_path)
    responses = [_resp(text=_LIST_HTML), _resp(text=_DETAIL_HTML)]
    with patch.object(dl.session, "get", side_effect=responses), \
         patch.object(dl.session, "head",
                      return_value=_resp(status=404)):
        assert dl.download_patch("subway") is None
