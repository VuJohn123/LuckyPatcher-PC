"""
i18n — Đa ngôn ngữ cho Lucky Patcher PC.

Cơ chế:
  - Danh sách ngôn ngữ: `assets/i18n/languages.json`.
  - Load từ `assets/i18n/<lang>.json` (nested dict).
  - Fallback: `en.json` → source string (không dịch).
  - Env override: `LP_LANG=vi|en|...` (default "en").
  - Runtime switch: `set_language("en")`.
  - Persistence: lựa chọn ngôn ngữ được lưu vào
    `<project_root>/workspace/language.json` và khôi phục ở lần chạy sau
    (env `LP_LANG` vẫn ưu tiên cao nhất).

Usage:
    from core.i18n import t, set_language, get_language

    t("main_window.title")             # → "Lucky Patcher PC v4"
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
from dataclasses import dataclass
from pathlib import Path
from threading import RLock

logger = logging.getLogger(__name__)

_UNDER_PYTEST = "pytest" in sys.modules

_LANG_DIR = Path(__file__).resolve().parent.parent.parent / "assets" / "i18n"
_MANIFEST_PATH = _LANG_DIR / "languages.json"
_DEFAULT_LANG = "en"
_FALLBACK_LANG = "en"


@dataclass(frozen=True)
class LanguageInfo:
    code: str
    name: str
    native_name: str
    rtl: bool = False


_FALLBACK_LANGUAGES: tuple[LanguageInfo, ...] = (
    LanguageInfo("en", "English", "English"),
)


def _load_manifest() -> tuple[LanguageInfo, ...]:
    try:
        with open(_MANIFEST_PATH, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        logger.warning("Load %s failed: %s", _MANIFEST_PATH, e)
        return _FALLBACK_LANGUAGES
    if not isinstance(data, dict):
        return _FALLBACK_LANGUAGES
    entries = data.get("languages")
    if not isinstance(entries, list):
        return _FALLBACK_LANGUAGES

    languages: list[LanguageInfo] = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        code = entry.get("code")
        name = entry.get("name")
        native = entry.get("native_name", name)
        if not isinstance(code, str) or not isinstance(name, str):
            continue
        if code in seen:
            continue
        if not isinstance(native, str) or not native:
            native = name
        seen.add(code)
        languages.append(LanguageInfo(
            code=code,
            name=name,
            native_name=native,
            rtl=bool(entry.get("rtl", False)),
        ))
    return tuple(languages) or _FALLBACK_LANGUAGES


LANGUAGES: tuple[LanguageInfo, ...] = _load_manifest()
SUPPORTED_LANGUAGES: tuple[str, ...] = tuple(
    language.code for language in LANGUAGES
)
_LANGUAGE_BY_CODE = {language.code: language for language in LANGUAGES}

_PREFS_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "workspace" / "language.json"
)

_current_lang: str = _DEFAULT_LANG
_translations: dict[str, dict] = {}
_lock = RLock()


def _read_persisted_lang() -> str | None:
    """Return the persisted language code, or None if unavailable."""
    if _UNDER_PYTEST:
        return None
    try:
        with open(_PREFS_PATH, encoding="utf-8") as f:
            data = json.load(f)
        lang = data.get("language") if isinstance(data, dict) else None
        if isinstance(lang, str) and lang in _LANGUAGE_BY_CODE:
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


_env_lang = os.environ.get("LP_LANG")
if _env_lang:
    if _env_lang in _LANGUAGE_BY_CODE:
        _current_lang = _env_lang
    else:
        logger.warning(
            "Unsupported LP_LANG=%r; using %s", _env_lang, _DEFAULT_LANG
        )
else:
    _persisted = _read_persisted_lang()
    if _persisted:
        _current_lang = _persisted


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


def get_language() -> str:
    return _current_lang


def get_language_info(lang: str) -> LanguageInfo | None:
    return _LANGUAGE_BY_CODE.get(lang)


def is_rtl(lang: str | None = None) -> bool:
    info = _LANGUAGE_BY_CODE.get(lang or _current_lang)
    return bool(info and info.rtl)


def set_language(lang: str) -> None:
    global _current_lang
    if lang not in _LANGUAGE_BY_CODE:
        logger.warning("Unsupported language: %s", lang)
        return
    with _lock:
        _current_lang = lang
        _ensure_loaded(lang)
    _write_persisted_lang(lang)
    logger.info("Language set to: %s", lang)


def available_languages() -> list[str]:
    """Return canonical language codes that have a translation file."""
    if not _LANG_DIR.exists():
        return list(SUPPORTED_LANGUAGES)
    present = {
        path.stem for path in _LANG_DIR.glob("*.json")
    } - {_MANIFEST_PATH.stem}
    ordered = [code for code in SUPPORTED_LANGUAGES if code in present]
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

    value = _lookup(_translations.get(_current_lang, {}), key)
    if value is None:
        value = _lookup(_translations.get(_FALLBACK_LANG, {}), key)
    if value is None:
        value = key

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
