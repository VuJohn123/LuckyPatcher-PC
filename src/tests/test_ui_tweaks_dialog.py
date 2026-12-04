"""UI test for TweaksDialog — categorized tweaks picker."""
from __future__ import annotations

import pytest
from PyQt6.QtCore import Qt

from ui.rebuild_tree_dialog import TWEAKS_TREE_STRUCTURE
from ui.tweaks_dialog import TweaksDialog

# Every tweak leaf key the dialog must expose (name:mode).
EXPECTED_KEYS = {
    "net:ssl_pinning",
    "net:cleartext",
    "native:ssl_unpin",
    "privacy:trackers",
    "ui:flag_secure",
    "ui:force_update",
    "ui:rating_prompt",
    "debug:debuggable",
    "backup:enable",
    "anti:analysis",
}


@pytest.fixture
def dialog(qtbot):
    dlg = TweaksDialog(
        app_name="Test App",
        package="com.example.test",
        parent=None,
    )
    qtbot.addWidget(dlg)
    return dlg


class TestTreeStructure:
    def test_all_tweak_keys_present(self, dialog):
        assert set(dialog.item_map) == EXPECTED_KEYS

    def test_four_themed_groups(self):
        # Network / Privacy / Capture / Debug
        assert len(TWEAKS_TREE_STRUCTURE) == 4
        group_keys = {g for g, _ in TWEAKS_TREE_STRUCTURE}
        assert group_keys == {
            "rebuild_tree.group.net",
            "rebuild_tree.group.privacy",
            "rebuild_tree.group.capture",
            "rebuild_tree.group.debug",
        }

    def test_all_leaves_start_unchecked(self, dialog):
        for item in dialog.item_map.values():
            assert item.checkState(0) == Qt.CheckState.Unchecked

    def test_tree_has_root(self, dialog):
        assert dialog.tree.topLevelItemCount() >= 1


class TestPreselect:
    def test_preselect_with_colon(self, qtbot):
        dlg = TweaksDialog("App", "com.test", preselected_action="net:ssl_pinning")
        qtbot.addWidget(dlg)
        assert "net:ssl_pinning" in dlg._collect_selection()

    def test_preselect_prefix_matches_all_variants(self, qtbot):
        dlg = TweaksDialog("App", "com.test", preselected_action="ui")
        qtbot.addWidget(dlg)
        selected = dlg._collect_selection()
        assert any(s.startswith("ui:") for s in selected)

    def test_preselect_unknown_no_crash(self, qtbot):
        dlg = TweaksDialog("App", "com.test", preselected_action="bogus")
        qtbot.addWidget(dlg)
        assert dlg._collect_selection() == []


class TestSelection:
    def test_select_all(self, dialog):
        dialog._select_all()
        assert len(dialog._collect_selection()) == len(dialog.item_map)

    def test_deselect_all(self, dialog):
        dialog._select_all()
        dialog._deselect_all()
        assert dialog._collect_selection() == []


class TestSummary:
    def test_summary_initial_zero(self, dialog):
        assert dialog.summary_lbl is not None
        assert "0 tweak" in dialog.summary_lbl.text()

    def test_summary_updates_on_check(self, dialog):
        dialog.item_map["net:ssl_pinning"].setCheckState(
            0, Qt.CheckState.Checked,
        )
        assert "1 tweak" in dialog.summary_lbl.text()


class TestApplySignal:
    def test_apply_emits_tweaks_requested(self, dialog, qtbot):
        dialog.item_map["net:ssl_pinning"].setCheckState(
            0, Qt.CheckState.Checked,
        )
        with qtbot.waitSignal(
            dialog.tweaks_requested, timeout=1000
        ) as blocker:
            dialog._on_apply()
        assert "net:ssl_pinning" in blocker.args[0]

    def test_apply_multi_comma_separated(self, dialog, qtbot):
        dialog.item_map["net:ssl_pinning"].setCheckState(
            0, Qt.CheckState.Checked,
        )
        dialog.item_map["privacy:trackers"].setCheckState(
            0, Qt.CheckState.Checked,
        )
        with qtbot.waitSignal(
            dialog.tweaks_requested, timeout=1000
        ) as blocker:
            dialog._on_apply()
        mode_str = blocker.args[0]
        assert "net:ssl_pinning" in mode_str
        assert "privacy:trackers" in mode_str
        assert "," in mode_str

    def test_apply_without_selection_warns(self, dialog, monkeypatch):
        called: list[bool] = []
        monkeypatch.setattr(
            "ui.tweaks_dialog.QMessageBox.warning",
            lambda *a, **kw: called.append(True),
        )
        dialog._on_apply()
        assert called, "Expected warning dialog"

    def test_apply_without_selection_no_signal(self, dialog, qtbot, monkeypatch):
        monkeypatch.setattr(
            "ui.tweaks_dialog.QMessageBox.warning",
            lambda *a, **kw: None,
        )
        with qtbot.assertNotEmitted(
            dialog.tweaks_requested, wait=200,
        ):
            dialog._on_apply()


class TestModeKeysResolve:
    """Every emitted tweak key must map to a real patcher mode."""

    def test_keys_in_mode_map(self):
        from core.mode_registry import MODE_MAP

        for key in EXPECTED_KEYS:
            assert key in MODE_MAP, f"{key} missing from MODE_MAP"
