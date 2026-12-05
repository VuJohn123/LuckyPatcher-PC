"""Settings import/export — round-trip the Lucky Patcher PC configuration file.

Export writes the active configuration to a ``.yaml`` or ``.json`` file for
sharing or backup. Import reads such a file, validates its structure against
the known defaults, then installs it as ``config/default.yaml`` (backing up the
previous file first).

Validation is conservative: unknown top-level sections and leaf values whose
type disagrees with the defaults are reported as warnings, never silently
coerced, so a malformed import cannot quietly change behaviour. The import is
still applied (LP's config is additive) but the caller can surface the warnings.
"""
from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path
from typing import Any

from core.config import _DEFAULTS, YAML_AVAILABLE

if YAML_AVAILABLE:
    import yaml

logger = logging.getLogger(__name__)


def config_path() -> Path:
    """Return the canonical user config path (<root>/config/default.yaml)."""
    root = Path(__file__).resolve().parent.parent.parent
    return root / "config" / "default.yaml"


def _read_raw(path: str) -> dict[str, Any]:
    """Load a config file as a dict. Supports .json and .yaml/.yml."""
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if path.lower().endswith(".json"):
        data = json.loads(text)
    elif YAML_AVAILABLE:
        data = yaml.safe_load(text)
    else:
        raise RuntimeError("PyYAML not installed; cannot read YAML config")
    if not isinstance(data, dict):
        raise ValueError("Config root must be a mapping/dict")
    return data


def _write_raw(data: dict[str, Any], path: str) -> None:
    """Write a config dict to .json or .yaml/.yml."""
    if path.lower().endswith(".json"):
        text = json.dumps(data, ensure_ascii=False, indent=2)
    elif YAML_AVAILABLE:
        text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    else:
        raise RuntimeError("PyYAML not installed; cannot write YAML config")
    Path(path).write_text(text, encoding="utf-8")


def validate_config(data: dict[str, Any]) -> list[str]:
    """Return human-readable warnings about a config dict.

    Flags unknown top-level sections and leaf values whose type conflicts with
    the built-in defaults. A non-empty list does not block import.
    """
    warnings: list[str] = []
    for key, value in data.items():
        if key not in _DEFAULTS:
            warnings.append(f"unknown section: {key}")
            continue
        default = _DEFAULTS[key]
        if isinstance(default, dict) and isinstance(value, dict):
            warnings.extend(_validate_section(key, value, default))
        elif (
            default is not None
            and not isinstance(value, type(default))
            and not (isinstance(default, float) and isinstance(value, int))
        ):
            # Allow int where float expected, but flag the rest.
            warnings.append(
                f"{key}: expected {type(default).__name__}, "
                f"got {type(value).__name__}"
            )
    return warnings


def _validate_section(
    section: str, value: dict[str, Any], default: dict[str, Any]
) -> list[str]:
    warnings: list[str] = []
    for k, v in value.items():
        if k not in default:
            warnings.append(f"unknown key: {section}.{k}")
            continue
        d = default[k]
        if isinstance(d, dict) and isinstance(v, dict):
            warnings.extend(_validate_section(f"{section}.{k}", v, d))
        elif (
            d is not None
            and not isinstance(v, type(d))
            and not (isinstance(d, float) and isinstance(v, int))
        ):
            warnings.append(
                f"{section}.{k}: expected {type(d).__name__}, "
                f"got {type(v).__name__}"
            )
    return warnings


def export_settings(
    output_path: str, config: dict[str, Any] | None = None
) -> tuple[bool, str]:
    """Export the active config to ``output_path``. Returns (ok, message)."""
    if config is None:
        src = config_path()
        try:
            config = _read_raw(str(src))
        except (OSError, ValueError, RuntimeError) as e:
            # Fall back to built-in defaults if the file is missing/bad.
            logger.debug("export fallback to defaults: %s", e)
            config = _DEFAULTS
    try:
        _write_raw(config, output_path)
        return True, output_path
    except (OSError, ValueError, RuntimeError) as e:
        logger.warning("export_settings failed: %s", e)
        return False, str(e)


def import_settings(input_path: str) -> tuple[bool, str, list[str]]:
    """Import a config file into config/default.yaml.

    Returns (ok, message, warnings). Backs up the existing config to
    ``default.yaml.bak`` before overwriting. Never fakes success.
    """
    try:
        data = _read_raw(input_path)
    except (OSError, ValueError, RuntimeError) as e:
        return False, f"read failed: {e}", []

    warnings = validate_config(data)

    dst = config_path()
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            shutil.copy2(dst, dst.with_suffix(".yaml.bak"))
        _write_raw(data, str(dst))
    except (OSError, RuntimeError) as e:
        return False, f"write failed: {e}", warnings

    return True, str(dst), warnings


# --------------------------------------------------------------------------- #
# In-app config editing (no manual file editing)
# --------------------------------------------------------------------------- #
def read_active_config() -> dict[str, Any]:
    """Return the active user config as a dict.

    Reads ``config/default.yaml`` and deep-merges it onto ``_DEFAULTS`` so the
    result always contains every known section/key. Falls back to a copy of the
    built-in defaults if the file is missing or unreadable.
    """
    src = config_path()
    user: dict[str, Any] = {}
    try:
        user = _read_raw(str(src))
    except (OSError, ValueError, RuntimeError) as e:
        logger.debug("read_active_config fallback to defaults: %s", e)
    merged = _deep_merge_copy(_DEFAULTS, user)
    return merged


def save_active_config(data: dict[str, Any]) -> tuple[bool, str]:
    """Persist a full config dict to ``config/default.yaml``.

    Backs up the previous file to ``default.yaml.bak`` first. Returns
    ``(ok, message)``. This is what the in-app settings editor calls instead of
    asking the user to edit the YAML by hand.
    """
    dst = config_path()
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists():
            shutil.copy2(dst, dst.with_suffix(".yaml.bak"))
        _write_raw(data, str(dst))
    except (OSError, RuntimeError, ValueError) as e:
        logger.warning("save_active_config failed: %s", e)
        return False, str(e)
    return True, str(dst)


def update_config_values(
    updates: dict[str, Any]
) -> tuple[bool, str, list[str]]:
    """Deep-merge ``updates`` into the active config and save it.

    ``updates`` is a (possibly nested) mapping of section -> key -> value, e.g.
    ``{"ui": {"font_size": 16}}``. Only the provided leaves change; everything
    else is preserved. Returns ``(ok, message, warnings)`` where warnings come
    from :func:`validate_config` on the merged result.
    """
    current = read_active_config()
    merged = _deep_merge_copy(current, updates)
    warnings = validate_config(merged)
    ok, msg = save_active_config(merged)
    return ok, msg, warnings


def _deep_merge_copy(
    base: dict[str, Any], override: dict[str, Any]
) -> dict[str, Any]:
    """Return a new dict: ``base`` deep-merged with ``override`` (no mutation)."""
    result: dict[str, Any] = {}
    for key, value in base.items():
        if isinstance(value, dict):
            result[key] = _deep_merge_copy(
                value, override.get(key, {}) or {}
            )
        else:
            result[key] = override.get(key, value)
    # Include override keys that are not present in base (additive config).
    for key, value in override.items():
        if key not in result:
            result[key] = value
    return result
