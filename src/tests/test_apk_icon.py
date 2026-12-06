"""Tests for core.apk_icon — APK launcher-icon extraction (Issue #7).

Regression: imported APKs never surfaced their real package icon, so the list /
detail header fell back to an emoji / default. ``extract_icon`` pulls the icon
bytes out of the APK and caches them to a PNG a QPixmap can load.
"""
from __future__ import annotations

from unittest.mock import patch

from core import apk_icon

# 1x1 transparent PNG.
_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


class _FakeAPK:
    def __init__(self, path):
        self._path = path

    def get_app_icon(self):
        return _PNG


def test_extract_icon_writes_png(tmp_path):
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"PK\x03\x04fake")
    with patch("androguard.core.apk.APK", _FakeAPK):
        out = apk_icon.extract_icon(str(apk))
    assert out is not None
    assert out.endswith(".png")
    with open(out, "rb") as f:
        assert f.read() == _PNG


def test_extract_icon_returns_none_without_androguard(tmp_path):
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"PK\x03\x04fake")
    with patch("androguard.core.apk.APK", side_effect=ImportError("no androguard")):
        assert apk_icon.extract_icon(str(apk)) is None


def test_extract_icon_returns_none_for_empty_icon(tmp_path):
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"PK\x03\x04fake")

    class _NoIcon:
        def __init__(self, path):
            pass

        def get_app_icon(self):
            return b""

    with patch("androguard.core.apk.APK", _NoIcon):
        assert apk_icon.extract_icon(str(apk)) is None


def test_package_icon_cache_roundtrip():
    apk_icon.cache_for_package("com.example", "/tmp/x.png")
    assert apk_icon.cached_for_package("com.example") == "/tmp/x.png"
    assert apk_icon.cached_for_package("com.unknown") is None
