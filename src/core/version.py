"""Single source of truth cho phiên bản ứng dụng.

Trước đây version bị lặp ở 4 nơi (`src/__init__.py`, `core/github_updater.py`,
log khởi động trong `ui/main_window.py`, `sidebar.version` trong i18n) và
lệch nhau (4.0.0 vs v5.0.0). Mọi nơi PHẢI import từ đây.
"""
from __future__ import annotations

VERSION = "5.6.0"

# Dùng cho User-Agent + hiển thị ngắn gọn.
VERSION_TAG = f"v{VERSION}"

# --- Home-made (beta) patch branding -------------------------------------- #
# Marks patches produced by this tool that do NOT originate from the original
# Lucky Patcher. Appended to output filenames and shown as a small colored
# badge in the UI / watermark metadata.
HOMEBREW_TAG = "[Beta]"
HOMEBREW_BADGE = "Beta, not from real LuckyPatcher"
HOMEBREW_BADGE_COLOR = "#d29922"
