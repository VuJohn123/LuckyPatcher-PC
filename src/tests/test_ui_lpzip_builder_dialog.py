"""UI test for LpzipBuilderDialog — table grouping + save validation."""
from __future__ import annotations

import zipfile

import pytest
from PyQt6.QtWidgets import QMessageBox

from ui.lpzip_builder_dialog import LpzipBuilderDialog


@pytest.fixture
def dialog(qtbot):
    dlg = LpzipBuilderDialog()
    qtbot.addWidget(dlg)
    return dlg


@pytest.fixture
def no_warning(monkeypatch):
    calls: list[tuple] = []

    def _w(parent, title, text, *a, **kw):
        calls.append((title, text))
        return QMessageBox.StandardButton.Ok

    monkeypatch.setattr(
        "ui.lpzip_builder_dialog.QMessageBox.warning", _w,
    )
    return calls


def _set_row(dlg, row: int, target: str, search: str, replace: str) -> None:
    dlg.table.item(row, 0).setText(target)
    dlg.table.item(row, 1).setText(search)
    dlg.table.item(row, 2).setText(replace)


class TestConstruction:
    def test_starts_with_one_row(self, dialog):
        assert dialog.table.rowCount() == 1

    def test_add_row(self, dialog):
        dialog._add_row()
        assert dialog.table.rowCount() == 2

    def test_del_row(self, dialog):
        dialog._add_row()
        dialog.table.setCurrentCell(1, 0)
        dialog._del_row()
        assert dialog.table.rowCount() == 1


class TestGrouping:
    def test_group_by_target(self, dialog):
        dialog._add_row()
        _set_row(dialog, 0, "classes.dex", "a", "b")
        _set_row(dialog, 1, "classes.dex", "c", "d")
        sections = dialog._collect_sections()
        assert len(sections) == 1
        assert sections[0][0] == "classes.dex"
        assert sections[0][1] == [("a", "b"), ("c", "d")]

    def test_multiple_targets(self, dialog):
        dialog._add_row()
        _set_row(dialog, 0, "a.dex", "x", "y")
        _set_row(dialog, 1, "b.dex", "p", "q")
        sections = dialog._collect_sections()
        assert [s[0] for s in sections] == ["a.dex", "b.dex"]

    def test_blank_rows_skipped(self, dialog):
        # Default row is blank.
        sections = dialog._collect_sections()
        assert sections == []


class TestSaveValidation:
    def test_no_name_warns(self, dialog, no_warning, qtbot):
        _set_row(dialog, 0, "classes.dex", "a", "b")
        with qtbot.assertNotEmitted(dialog.accepted, wait=100):
            dialog._on_save()
        assert len(no_warning) == 1

    def test_no_ops_warns(self, dialog, no_warning, qtbot):
        dialog.name_input.setText("P")
        with qtbot.assertNotEmitted(dialog.accepted, wait=100):
            dialog._on_save()
        assert len(no_warning) == 1

    def test_save_txt(self, dialog, tmp_path, monkeypatch):
        dialog.name_input.setText("P")
        _set_row(dialog, 0, "classes.dex", "a", "b")
        out = tmp_path / "out.txt"
        monkeypatch.setattr(
            "ui.lpzip_builder_dialog.QFileDialog.getSaveFileName",
            lambda *a, **k: (str(out), ""),
        )
        dialog.format_combo.setCurrentIndex(1)  # .txt
        dialog._on_save()
        assert out.exists()
        assert "a -> b" in out.read_text(encoding="utf-8")
        assert dialog.saved_path == str(out)

    def test_save_lpzip(self, dialog, tmp_path, monkeypatch):
        dialog.name_input.setText("ZipP")
        _set_row(dialog, 0, "classes.dex", "a", "b")
        out = tmp_path / "out.lpzip"
        monkeypatch.setattr(
            "ui.lpzip_builder_dialog.QFileDialog.getSaveFileName",
            lambda *a, **k: (str(out), ""),
        )
        dialog.format_combo.setCurrentIndex(0)  # .lpzip
        dialog._on_save()
        assert out.exists()
        with zipfile.ZipFile(out) as z:
            assert any(n.endswith(".txt") for n in z.namelist())
