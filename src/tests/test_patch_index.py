"""Test PatchIndex — discovery, detail enrichment, disk cache, ranking."""

from patcher.patch_index import PatchIndex
from patcher.patch_matcher import AppIdentity


class _FakeDownloader:
    """In-memory stand-in for CustomPatchDownloader."""

    def __init__(self, search_map, detail_map):
        self.search_map = search_map
        self.detail_map = detail_map
        self.detail_calls = []

    def search_patches(self, query):
        return [dict(c) for c in self.search_map.get(query, [])]

    def fetch_detail(self, url):
        self.detail_calls.append(url)
        return self.detail_map.get(url)


def _card(name, url, version=""):
    return {"name": name, "url": url, "version": version, "package": ""}


def test_find_for_package_matches_and_ranks(tmp_path):
    ident = AppIdentity(package="com.x", name="Cool", version="1.0")
    dl = _FakeDownloader(
        search_map={"Cool": [
            _card("Cool", "u_wrongver", version="2.0"),
            _card("Cool", "u_right", version="1.0"),
        ]},
        detail_map={
            "u_wrongver": {"package": "com.x", "version": "2.0"},
            "u_right": {"package": "com.x", "version": "1.0"},
        },
    )
    idx = PatchIndex(downloader=dl, cache_dir=str(tmp_path), log_callback=lambda *_: None)
    out = idx.find_for_package(ident)
    assert [c["url"] for c in out] == ["u_right", "u_wrongver"]
    assert out[0]["package"] == "com.x"


def test_find_drops_mismatched_package(tmp_path):
    ident = AppIdentity(package="com.x", name="Cool")
    dl = _FakeDownloader(
        search_map={"Cool": [
            _card("Cool", "u_other"),
            _card("Cool", "u_ok"),
        ]},
        detail_map={
            "u_other": {"package": "com.other", "version": ""},
            "u_ok": {"package": "com.x", "version": ""},
        },
    )
    idx = PatchIndex(downloader=dl, cache_dir=str(tmp_path), log_callback=lambda *_: None)
    out = idx.find_for_package(ident)
    assert [c["url"] for c in out] == ["u_ok"]


def test_cache_prevents_second_detail_fetch(tmp_path):
    ident = AppIdentity(package="com.x", name="Cool")
    dl = _FakeDownloader(
        search_map={"Cool": [_card("Cool", "u1")]},
        detail_map={"u1": {"package": "com.x", "version": "3.0"}},
    )
    idx = PatchIndex(downloader=dl, cache_dir=str(tmp_path), log_callback=lambda *_: None)
    idx.find_for_package(ident)
    first = len(dl.detail_calls)
    idx.find_for_package(ident)
    assert len(dl.detail_calls) == first  # served from cache, no new fetch


def test_cache_expiry_refetches(tmp_path):
    ident = AppIdentity(package="com.x", name="Cool")
    dl = _FakeDownloader(
        search_map={"Cool": [_card("Cool", "u1")]},
        detail_map={"u1": {"package": "com.x", "version": "3.0"}},
    )
    idx = PatchIndex(
        downloader=dl, cache_dir=str(tmp_path), ttl_seconds=0,
        log_callback=lambda *_: None,
    )
    idx.find_for_package(ident)
    first = len(dl.detail_calls)
    idx.find_for_package(ident)
    assert len(dl.detail_calls) > first  # ttl=0 -> always stale


def test_no_candidates_returns_empty(tmp_path):
    idx = PatchIndex(
        downloader=_FakeDownloader({}, {}), cache_dir=str(tmp_path),
        log_callback=lambda *_: None,
    )
    assert idx.find_for_package(AppIdentity(package="com.x", name="Zzz")) == []


def test_search_by_package_name_also_used(tmp_path):
    ident = AppIdentity(package="com.x", name="")
    dl = _FakeDownloader(
        search_map={"com.x": [_card("App", "u1")]},
        detail_map={"u1": {"package": "com.x", "version": ""}},
    )
    idx = PatchIndex(downloader=dl, cache_dir=str(tmp_path), log_callback=lambda *_: None)
    out = idx.find_for_package(ident)
    assert [c["url"] for c in out] == ["u1"]


def test_detail_failure_leaves_candidate_unmatched(tmp_path):
    ident = AppIdentity(package="com.x", name="Cool")
    dl = _FakeDownloader(
        search_map={"Cool": [_card("Cool", "u1")]},
        detail_map={},  # fetch_detail returns None
    )
    idx = PatchIndex(downloader=dl, cache_dir=str(tmp_path), log_callback=lambda *_: None)
    # No package confirmed and no name overlap beyond "cool" vs "Cool" -> matches by name.
    out = idx.find_for_package(ident)
    # Candidate has empty package; name tokens {cool} overlap -> survives as name match.
    assert all(c["url"] == "u1" for c in out)
