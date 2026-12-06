"""
Auto-updater qua GitHub raw.

Fetch version.json từ raw.githubusercontent.com, so sánh version,
emit signal nếu có update mới. Non-blocking, chạy trong thread riêng.

Format version.json (served from this repo's main branch):
{
  "version": "5.5.0",
  "release_date": "2026-12-03",
  "min_python": "3.11",
  "changelog": ["Fix X", "Add Y"],
  "download_url": "https://github.com/VuJohn123/LuckyPatcher-PC/releases"
}
"""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

from core.version import VERSION

logger = logging.getLogger(__name__)


CURRENT_VERSION = VERSION

# Points at this project's own repository. The old URL referenced
# Freezdy413485/LuckyPatcher-PC, which does not exist (404 on every startup).
DEFAULT_UPDATE_URL = (
    "https://raw.githubusercontent.com/VuJohn123/"
    "LuckyPatcher-PC/main/version.json"
)


@dataclass
class UpdateInfo:
    version: str
    release_date: str = ""
    changelog: list[str] = field(default_factory=list)
    download_url: str = ""
    min_python: str = ""

    def to_html(self) -> str:
        lines = [
            f"<b>New version: {self.version}</b>",
            f"Release date: {self.release_date}" if self.release_date else "",
            "",
        ]
        if self.changelog:
            lines.append("<b>Changes:</b>")
            for item in self.changelog:
                lines.append(f"  • {item}")
        if self.min_python:
            lines.append("")
            lines.append(f"Requires Python ≥ {self.min_python}")
        return "<br>".join(
            line for line in lines if line is not None
        )


def _parse_version(v: str) -> tuple[int, int, int, int]:
    """
    Parse '4.1.2' → (4, 1, 2, 0).
    Luôn pad đủ 4 phần để tuple so sánh chính xác:
      - '4.1'         → (4, 1, 0, 0)
      - '4.1.2'       → (4, 1, 2, 0)
      - '4.1.2-beta'  → (4, 1, 2, 0)
      - '4.1.2.3.4'   → (4, 1, 2, 3)  (cap 4)
    Suffix không phải digit bị strip: '2-beta' → '2'.
    """
    parts: list[int] = []
    for p in v.split("."):
        digits = "".join(c for c in p if c.isdigit())
        parts.append(int(digits) if digits else 0)

    # Cap 4 phần
    parts = parts[:4]

    # Pad về đủ 4 phần
    while len(parts) < 4:
        parts.append(0)

    return (parts[0], parts[1], parts[2], parts[3])


def _is_newer(remote: str, current: str) -> bool:
    return _parse_version(remote) > _parse_version(current)


class GitHubUpdater:
    """Checker — không block UI, chạy trong thread riêng."""

    def __init__(
        self,
        update_url: str = DEFAULT_UPDATE_URL,
        current_version: str = CURRENT_VERSION,
        timeout: float = 8.0,
    ):
        self.update_url = update_url
        self.current_version = current_version
        self.timeout = timeout

    def check_sync(self) -> UpdateInfo | None:
        """Chạy đồng bộ — dùng cho CLI hoặc gọi trong thread."""
        try:
            import requests
        except ImportError:
            logger.warning("requests not installed — skipping update check")
            return None

        try:
            resp = requests.get(
                self.update_url,
                timeout=self.timeout,
                headers={"User-Agent": f"LuckyPatcher-PC/{self.current_version}"},
            )
            # A missing version.json is a deployment gap, not an error worth
            # logging at INFO on every startup.
            if resp.status_code == 404:
                logger.debug(
                    "Update manifest not found (%s)", self.update_url
                )
                return None
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            logger.info("Update check failed: %s", e)
            return None

        remote_version = str(data.get("version", "")).strip()
        if not remote_version:
            return None

        if not _is_newer(remote_version, self.current_version):
            logger.info(
                "Already on latest version (%s)", self.current_version
            )
            return None

        return UpdateInfo(
            version=remote_version,
            release_date=str(data.get("release_date", "")),
            changelog=list(data.get("changelog", [])),
            download_url=str(data.get("download_url", "")),
            min_python=str(data.get("min_python", "")),
        )

    def check_async(
        self, callback: Callable[[UpdateInfo | None], None]
    ) -> None:
        """
        Chạy check trong thread riêng. callback nhận UpdateInfo hoặc None.
        Callback SẼ chạy trong worker thread — caller phải tự đẩy về
        main thread bằng Qt signal nếu cần update UI.
        """
        def _worker():
            try:
                info = self.check_sync()
            except Exception as e:
                logger.exception("Updater worker crashed: %s", e)
                info = None
            try:
                callback(info)
            except Exception as e:
                logger.exception("Updater callback failed: %s", e)

        threading.Thread(target=_worker, daemon=True).start()
