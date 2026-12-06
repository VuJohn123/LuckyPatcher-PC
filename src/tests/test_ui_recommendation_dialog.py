"""UI test for RecommendationDialog (v5.7.0)."""
from __future__ import annotations

from core.patch_recommender import recommend
from ui.recommendation_dialog import RecommendationDialog


def _license_plan():
    return recommend([{
        "type": "license", "color": "green",
        "title": "License Verification Found",
        "description": "Class: Lx/LicenseValidator;",
        "details": ["Lx/LicenseValidator;"], "action": "remove_license",
    }])


def test_dialog_builds_with_plan(qtbot):
    dlg = RecommendationDialog(_license_plan())
    qtbot.addWidget(dlg)
    assert dlg.plan is not None
    # Cards render (title label present).
    from PyQt6.QtWidgets import QLabel
    texts = [lbl.text() for lbl in dlg.findChildren(QLabel) if lbl.text()]
    assert any("Remove License Verification" in t for t in texts)


def test_dialog_empty_plan_no_select_button(qtbot):
    dlg = RecommendationDialog(recommend([]))
    qtbot.addWidget(dlg)
    from PyQt6.QtWidgets import QPushButton
    labels = [b.text() for b in dlg.findChildren(QPushButton)]
    assert not any("Select these modes" in t for t in labels)


def test_select_emits_keys_and_accepts(qtbot):
    dlg = RecommendationDialog(_license_plan())
    qtbot.addWidget(dlg)
    from PyQt6.QtWidgets import QPushButton
    btn = next(
        b for b in dlg.findChildren(QPushButton)
        if "Select these modes" in b.text()
    )
    with qtbot.waitSignal(dlg.select_requested, timeout=1000) as blocker:
        btn.click()
    assert blocker.args == [["license:auto"]]
