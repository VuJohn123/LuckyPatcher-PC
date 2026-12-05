"""Colour-scheme translation for LP-exact list colours (opt-in).

Lucky Patcher encodes patchability as list colours. Lucky Patcher PC's default palette
differs from LP's on three signals:

    feature        Lucky Patcher PC (classic)   LP-exact
    license        green             green
    iap            green             purple
    ads            blue              cyan
    custom_patch   yellow            yellow
    system         orange            orange
    system_boot    purple            magenta
    packer         red               red

Translation is keyed on the finding *type* (not the colour name) because
``purple`` means system_boot in the classic scheme but iap in the LP scheme;
a name-only remap would be ambiguous. The LP-exact palette is opt-in via
``ui.lp_colors`` (config) or ``LP_UI_LP_COLORS`` (env); the default keeps the
classic behaviour so existing UX and tests are unchanged.
"""
from __future__ import annotations

import logging
import os
from typing import Any

logger = logging.getLogger(__name__)

# Feature type -> colour, per scheme.
_CLASSIC_COLORS: dict[str, str] = {
    "license": "green",
    "iap": "green",
    "ads": "blue",
    "custom_patch": "yellow",
    "system": "orange",
    "system_boot": "purple",
    "packer": "red",
    "license_packed": "red",
}

_LP_COLORS: dict[str, str] = {
    "license": "green",
    "iap": "purple",
    "ads": "cyan",
    "custom_patch": "yellow",
    "system": "orange",
    "system_boot": "magenta",
    "packer": "red",
    "license_packed": "red",
}


def color_for_type(finding_type: str, lp_mode: bool) -> str | None:
    """Return the colour for a finding type under the chosen scheme."""
    table = _LP_COLORS if lp_mode else _CLASSIC_COLORS
    return table.get(finding_type)


def remap_findings(
    findings: list[dict[str, Any]], lp_mode: bool
) -> list[dict[str, Any]]:
    """Return a copy of ``findings`` with colours adjusted for ``lp_mode``.

    Only findings whose ``type`` is known are touched; unknown types keep
    their original colour. Never mutates the input.
    """
    if not lp_mode:
        return findings
    out: list[dict[str, Any]] = []
    for f in findings:
        ftype = f.get("type")
        new_color = color_for_type(ftype, lp_mode) if ftype else None
        if new_color is not None and new_color != f.get("color"):
            f = {**f, "color": new_color}
        out.append(f)
    return out


def lp_colors_enabled(config: dict[str, Any] | None = None) -> bool:
    """Resolve the opt-in flag. Env ``LP_UI_LP_COLORS`` wins over config.

    Falls back to reading ``ui.lp_colors`` from config/default.yaml, then
    ``False``. Never raises.
    """
    env = os.environ.get("LP_UI_LP_COLORS")
    if env is not None:
        return env.strip().lower() in ("1", "true", "yes", "on")
    if config is not None:
        return bool(config.get("ui", {}).get("lp_colors", False))
    try:
        from core.settings_io import _read_raw, config_path

        data = _read_raw(str(config_path()))
        return bool(data.get("ui", {}).get("lp_colors", False))
    except Exception as e:  # pragma: no cover - defensive
        logger.debug("lp_colors_enabled fallback: %s", e)
        return False
