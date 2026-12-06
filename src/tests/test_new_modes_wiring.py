"""Wiring tests for the new tweak modes: registry, lazy loader, risk, pipeline."""
from __future__ import annotations

from core.lazy_loader import CLASS_NAME_MAP, PATCHER_MAP, get_patcher_class
from core.mode_registry import MODE_MAP, PARALLEL_GROUPS, get_mode_group
from core.pipeline_executor import _classify_modes
from core.ui_mode import ACTION_META, RiskLevel, action_risk

# mode-string (tree leaf key) -> mapped value
NEW_MODES = {
    "net:ssl_pinning": "net_ssl_pinning",
    "net:cleartext": "net_cleartext",
    "ui:flag_secure": "ui_flag_secure",
    "ui:force_update": "ui_force_update",
    "ui:rating_prompt": "ui_rating_prompt",
    "debug:debuggable": "debug_debuggable",
    "backup:enable": "backup_enable",
    "anti:analysis": "anti_analysis",
    "privacy:trackers": "privacy_trackers",
    "privacy:strip_dangerous_perms": "strip_dangerous_perms",
    "net:offline": "net_offline",
    "integrity:disable_crc": "disable_crc",
    "native:ssl_unpin": "native_ssl_unpin",
}

# Original-feature modes added in the "enchant originals" pass.
ORIGINAL_MODES = {
    "pairip:bypass": "pairip",
    "license:pairip": "pairip",
    "license:dex": "license",
    "license:reverse": "license_reverse",
    "ads:remove": "ads",
    "ads:links": "ads_break",
}


class TestModeRegistry:
    def test_all_modes_registered(self):
        for key, mapped in NEW_MODES.items():
            assert MODE_MAP[key] == mapped

    def test_manifest_group_serializes_editors(self):
        assert set(PARALLEL_GROUPS["manifest_group"]) == {
            "debug_debuggable", "backup_enable", "net_cleartext", "pairip",
            "strip_dangerous_perms",
        }

    def test_manifest_editors_grouped(self):
        for m in (
            "debug_debuggable", "backup_enable", "net_cleartext", "pairip",
            "strip_dangerous_perms",
        ):
            assert get_mode_group(m) == "manifest_group"


class TestLazyLoader:
    def test_all_modes_resolve_to_class(self):
        for mapped in NEW_MODES.values():
            assert mapped in PATCHER_MAP
            assert mapped in CLASS_NAME_MAP
            assert get_patcher_class(mapped) is not None


class TestUIMode:
    def test_all_actions_have_meta(self):
        for key in NEW_MODES:
            assert key in ACTION_META

    def test_risk_levels(self):
        assert action_risk("net:ssl_pinning") is RiskLevel.CAUTION
        assert action_risk("ui:flag_secure") is RiskLevel.SAFE
        assert action_risk("debug:debuggable") is RiskLevel.DANGEROUS
        assert action_risk("anti:analysis") is RiskLevel.DANGEROUS
        assert action_risk("native:ssl_unpin") is RiskLevel.DANGEROUS

    def test_open_tweaks_action_safe_and_visible(self):
        assert "open_tweaks" in ACTION_META
        assert action_risk("open_tweaks") is RiskLevel.SAFE
        from core.ui_mode import UIMode, action_visible
        assert action_visible("open_tweaks", UIMode.BEGINNER)


class TestOriginalModes:
    def test_modes_registered(self):
        for key, mapped in ORIGINAL_MODES.items():
            assert MODE_MAP[key] == mapped

    def test_modes_resolve_to_class(self):
        for mapped in set(ORIGINAL_MODES.values()):
            assert mapped in PATCHER_MAP
            assert mapped in CLASS_NAME_MAP
            assert get_patcher_class(mapped) is not None

    def test_pairip_action_meta_dangerous(self):
        assert "pairip:bypass" in ACTION_META
        assert action_risk("pairip:bypass") is RiskLevel.DANGEROUS


class TestPipelineClassification:
    def test_manifest_editors_serialized(self):
        modes = ["debug_debuggable", "backup_enable", "net_cleartext"]
        parallel, sequential = _classify_modes(modes)
        # exactly one manifest editor runs in the parallel phase
        manifest_in_parallel = [m for m in parallel if m in modes]
        assert len(manifest_in_parallel) == 1
        assert len(sequential) == 2

    def test_independent_modes_parallel(self):
        modes = ["net_ssl_pinning", "ui_flag_secure", "anti_analysis"]
        parallel, sequential = _classify_modes(modes)
        assert set(parallel) == set(modes)
        assert sequential == []
