"""
Extract an APK's own launcher icon to a raster file for GUI display.

The app list and detail header used to fall back to an emoji / default icon
because imported APKs never surfaced their real package icon. This helper reads
the icon bytes straight out of the APK (via androguard's ``get_app_icon``) and
writes them to a small on-disk cache, returning a path a ``QPixmap`` can load.

Best-effort and cosmetic only: it never raises. Any failure (no androguard,
corrupt APK, no icon) returns ``None`` so the caller keeps its fallback.
"""
from __future__ import annotations

import contextlib
import hashlib
import logging
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)

# Cache extracted icons by content key so repeated imports of the same APK are
# cheap and the temp dir does not grow unbounded within a session.
_CACHE_DIR = Path(tempfile.gettempdir()) / "lp_pc_icons"

# package -> icon path, populated as APKs are analyzed. Lets the installed-apps
# list reuse an icon it has already seen without re-parsing the APK.
_PACKAGE_ICON_CACHE: dict[str, str] = {}


def _cache_dir() -> Path:
    with contextlib.suppress(OSError):
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return _CACHE_DIR


def _ext_for(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ".png"


def extract_icon(apk_path: str) -> str | None:
    """Return a path to the APK's icon image, or ``None`` on any failure."""
    try:
        from androguard.core.apk import APK

        data = APK(apk_path).get_app_icon()
        if not data:
            return None
        key = hashlib.sha1(str(apk_path).encode("utf-8")).hexdigest()[:16]
        out = _cache_dir() / f"{key}{_ext_for(data)}"
        if not out.exists():
            out.write_bytes(data)
        return str(out)
    except Exception:  # noqa: BLE001 - cosmetic, never fatal
        logger.debug("Icon extraction failed for %s", apk_path, exc_info=True)
        return None


def cache_for_package(package: str, icon_path: str) -> None:
    """Remember ``package`` → ``icon_path`` for the installed-apps list."""
    if package and icon_path:
        _PACKAGE_ICON_CACHE[package] = icon_path


def cached_for_package(package: str) -> str | None:
    """Return a previously-extracted icon path for ``package`` (or None)."""
    return _PACKAGE_ICON_CACHE.get(package)


__all__ = [
    "extract_icon",
    "cache_for_package",
    "cached_for_package",
]
