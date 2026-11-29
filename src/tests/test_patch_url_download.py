"""Test CustomPatchDownloader.download_from_url — SSRF guard + download."""
from __future__ import annotations

from patcher.custom_patch_downloader import CustomPatchDownloader


class _FakeResp:
    def __init__(self, content: bytes):
        self.content = content

    def raise_for_status(self):
        return None


class _FakeSession:
    def __init__(self, content: bytes):
        self._content = content
        self.last_url = None

    def get(self, url, timeout=None):
        self.last_url = url
        return _FakeResp(self._content)


def _make(tmp_path, content=b"patchdata"):
    d = CustomPatchDownloader(download_dir=str(tmp_path), log_callback=lambda *_: None)
    d.session = _FakeSession(content)
    return d


def test_rejects_http(tmp_path):
    d = _make(tmp_path)
    assert d.download_from_url("http://example.com/p.lpzip") is None


def test_rejects_private_ip(tmp_path):
    d = _make(tmp_path)
    assert d.download_from_url("https://192.168.1.1/p.lpzip") is None
    assert d.download_from_url("https://127.0.0.1/p.lpzip") is None


def test_rejects_metadata_endpoint(tmp_path):
    d = _make(tmp_path)
    assert d.download_from_url("https://169.254.169.254/p.lpzip") is None


def test_downloads_valid_https(tmp_path):
    d = _make(tmp_path, b"hello-patch")
    out = d.download_from_url("https://example.com/patches/mypatch.lpzip")
    assert out is not None
    from pathlib import Path
    assert Path(out).read_bytes() == b"hello-patch"
    assert out.endswith("mypatch.lpzip")


def test_defaults_extension(tmp_path):
    d = _make(tmp_path)
    out = d.download_from_url("https://example.com/download/abc")
    assert out is not None
    assert out.endswith(".lpzip")


def test_size_limit_enforced(tmp_path, monkeypatch):
    d = _make(tmp_path, b"x" * 100)
    d.max_download_size = 10  # tiny limit
    assert d.download_from_url("https://example.com/big.lpzip") is None
