"""
i18n — Đa ngôn ngữ cho LP-PC Suite.

Cơ chế:
  - Load từ `assets/i18n/<lang>.json` (nested dict).
  - Fallback: `en.json` → source string (không dịch).
  - Env override: `LP_LANG=vi|en|...` (default "en").
  - Runtime switch: `set_language("en")`.
  - Persistence: lựa chọn ngôn ngữ được lưu vào
    `<project_root>/workspace/language.json` và khôi phục ở lần chạy sau
    (env `LP_LANG` vẫn ưu tiên cao nhất).

Usage:
    from core.i18n import t, set_language, get_language

    t("main_window.title")             # → "LP-PC Suite v4"
    t("sidebar.apps")                  # → "Ứng dụng đã cài"
    t("status.loaded", count=5)        # → "Đã tải 5 ứng dụng"

Fallback chain:
    1. current lang → key
    2. en → key
    3. return key (source string)
"""
from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from threading import RLock

logger = logging.getLogger(__name__)

# Persistence is a runtime convenience; keep it inert under pytest so the
# default-language contract and the repo workspace stay untouched in tests.
_UNDER_PYTEST = "pytest" in sys.modules

_LANG_DIR = Path(__file__).resolve().parent.parent.parent / "assets" / "i18n"
_DEFAULT_LANG = "en"
_FALLBACK_LANG = "en"

# Canonical language codes shipped with the app. Single source of truth so the
# UI never has to hardcode the list in multiple places.
SUPPORTED_LANGUAGES: tuple[str, ...] = (
    "vi", "en", "zh", "ru", "es", "pt", "tr", "id",
)

# Where the user's language choice is persisted across restarts.
_PREFS_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "workspace" / "language.json"
)

_current_lang: str = os.environ.get("LP_LANG", _DEFAULT_LANG)
_translations: dict[str, dict] = {}
_lock = RLock()


# ============================================================
# PERSISTENCE
# ============================================================
def _read_persisted_lang() -> str | None:
    """Return the persisted language code, or None if unavailable."""
    if _UNDER_PYTEST:
        return None
    try:
        with open(_PREFS_PATH, encoding="utf-8") as f:
            data = json.load(f)
        lang = data.get("language") if isinstance(data, dict) else None
        if isinstance(lang, str) and lang in SUPPORTED_LANGUAGES:
            return lang
    except (OSError, json.JSONDecodeError):
        pass
    return None


def _write_persisted_lang(lang: str) -> None:
    """Persist language choice; never raise on I/O failure."""
    if _UNDER_PYTEST:
        return
    try:
        _PREFS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(_PREFS_PATH, "w", encoding="utf-8") as f:
            json.dump({"language": lang}, f, ensure_ascii=False, indent=2)
            f.write("\n")
    except OSError as e:
        logger.debug("Could not persist language %s: %s", lang, e)


# Resolve initial language: env LP_LANG wins, else persisted, else default.
if "LP_LANG" not in os.environ:
    _persisted = _read_persisted_lang()
    if _persisted:
        _current_lang = _persisted


# ============================================================
# LOAD
# ============================================================
def _load_lang(lang: str) -> dict:
    """Load translations từ JSON. Return {} nếu fail."""
    path = _LANG_DIR / f"{lang}.json"
    if not path.exists():
        logger.debug("Missing translation file: %s", path)
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        logger.warning("Load %s failed: %s", path, e)
        return {}


def _ensure_loaded(lang: str) -> None:
    with _lock:
        if lang not in _translations:
            _translations[lang] = _load_lang(lang)


# ============================================================
# PUBLIC
# ============================================================
def get_language() -> str:
    return _current_lang


def set_language(lang: str) -> None:
    global _current_lang
    with _lock:
        _current_lang = lang
        _ensure_loaded(lang)
    _write_persisted_lang(lang)
    logger.info("Language set to: %s", lang)


def available_languages() -> list[str]:
    """Return list of lang codes có file JSON (canonical order first)."""
    if not _LANG_DIR.exists():
        return list(SUPPORTED_LANGUAGES)
    present = {p.stem for p in _LANG_DIR.glob("*.json")}
    ordered = [c for c in SUPPORTED_LANGUAGES if c in present]
    # Include any extra JSON not in the canonical list (sorted) at the end.
    ordered += sorted(present - set(SUPPORTED_LANGUAGES))
    return ordered or list(SUPPORTED_LANGUAGES)


def t(key: str, **fmt) -> str:
    """
    Translate key. Support nested key bằng dấu ".":
        "main_window.title"
    Format placeholders: t("loaded", count=5) → "...5..."

    Fallback: current lang → en → key.
    """
    _ensure_loaded(_current_lang)
    if _current_lang != _FALLBACK_LANG:
        _ensure_loaded(_FALLBACK_LANG)

    # Try current lang
    value = _lookup(_translations.get(_current_lang, {}), key)
    if value is None:
        value = _lookup(_translations.get(_FALLBACK_LANG, {}), key)
    if value is None:
        value = key

    # Format placeholders
    if fmt:
        try:
            return value.format(**fmt)
        except (KeyError, ValueError):
            return value
    return value


def _lookup(data: dict, key: str):
    """Lookup nested key. Return None nếu không có."""
    parts = key.split(".")
    current: dict | None = data
    for p in parts:
        if not isinstance(current, dict):
            return None
        current = current.get(p)
        if current is None:
            return None
    return current if isinstance(current, str) else None
