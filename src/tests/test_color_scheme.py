"""Test core/color_scheme.py — LP-exact colour translation (opt-in)."""
from __future__ import annotations

from core.color_scheme import (
    color_for_type,
    lp_colors_enabled,
    remap_findings,
)


# ============================================================
# color_for_type
# ============================================================
def test_classic_ads_is_blue():
    assert color_for_type("ads", lp_mode=False) == "blue"


def test_lp_ads_is_cyan():
    assert color_for_type("ads", lp_mode=True) == "cyan"


def test_classic_iap_is_green():
    assert color_for_type("iap", lp_mode=False) == "green"


def test_lp_iap_is_purple():
    assert color_for_type("iap", lp_mode=True) == "purple"


def test_classic_system_boot_is_purple():
    assert color_for_type("system_boot", lp_mode=False) == "purple"


def test_lp_system_boot_is_magenta():
    assert color_for_type("system_boot", lp_mode=True) == "magenta"


def test_system_orange_both_schemes():
    assert color_for_type("system", lp_mode=False) == "orange"
    assert color_for_type("system", lp_mode=True) == "orange"


def test_license_green_both_schemes():
    assert color_for_type("license", lp_mode=False) == "green"
    assert color_for_type("license", lp_mode=True) == "green"


def test_packer_red_both_schemes():
    assert color_for_type("packer", lp_mode=False) == "red"
    assert color_for_type("packer", lp_mode=True) == "red"


def test_unknown_type_none():
    assert color_for_type("watermark", lp_mode=False) is None
    assert color_for_type("watermark", lp_mode=True) is None


# ============================================================
# remap_findings
# ============================================================
def test_remap_noop_when_classic():
    findings = [{"type": "ads", "color": "blue"}]
    assert remap_findings(findings, lp_mode=False) is findings


def test_remap_ads_to_cyan():
    findings = [{"type": "ads", "color": "blue"}]
    out = remap_findings(findings, lp_mode=True)
    assert out[0]["color"] == "cyan"
    # input not mutated
    assert findings[0]["color"] == "blue"


def test_remap_iap_to_purple():
    findings = [{"type": "iap", "color": "green"}]
    out = remap_findings(findings, lp_mode=True)
    assert out[0]["color"] == "purple"


def test_remap_system_boot_to_magenta():
    findings = [{"type": "system_boot", "color": "purple"}]
    out = remap_findings(findings, lp_mode=True)
    assert out[0]["color"] == "magenta"


def test_remap_unknown_type_untouched():
    findings = [{"type": "watermark", "color": None}]
    out = remap_findings(findings, lp_mode=True)
    assert out[0]["color"] is None


def test_remap_preserves_other_keys():
    findings = [{"type": "ads", "color": "blue", "title": "Ads found"}]
    out = remap_findings(findings, lp_mode=True)
    assert out[0]["title"] == "Ads found"
    assert out[0]["type"] == "ads"


# ============================================================
# lp_colors_enabled
# ============================================================
def test_enabled_default_false():
    assert lp_colors_enabled(config={}) is False


def test_enabled_from_config():
    assert lp_colors_enabled(config={"ui": {"lp_colors": True}}) is True
    assert lp_colors_enabled(config={"ui": {"lp_colors": False}}) is False


def test_env_overrides_config(monkeypatch):
    monkeypatch.setenv("LP_UI_LP_COLORS", "true")
    assert lp_colors_enabled(config={"ui": {"lp_colors": False}}) is True
    monkeypatch.setenv("LP_UI_LP_COLORS", "0")
    assert lp_colors_enabled(config={"ui": {"lp_colors": True}}) is False


def test_env_various_truthy(monkeypatch):
    for v in ("1", "true", "YES", "on", "On"):
        monkeypatch.setenv("LP_UI_LP_COLORS", v)
        assert lp_colors_enabled(config={}) is True


def test_env_falsey(monkeypatch):
    for v in ("0", "false", "no", "off", ""):
        monkeypatch.setenv("LP_UI_LP_COLORS", v)
        assert lp_colors_enabled(config={}) is False
