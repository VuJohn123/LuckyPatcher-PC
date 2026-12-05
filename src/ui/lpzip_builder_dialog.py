"""Lucky Patcher PC custom-patch builder dialog — author .txt / .lpzip patches in-app.

A flat operations table (target file | search | replace) is grouped by target
file into LP sections on save. Masks (** * ? <reg> <label> <any>) are supported
in the search column; a hint line documents them.
"""
from __future__ import annotations

from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from core.i18n import t
from core.lpzip_builder import build_from_sections, write_lpzip, write_txt

# Column indices.
_COL_TARGET = 0
_COL_SEARCH = 1
_COL_REPLACE = 2


class LpzipBuilderDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("dialog.lpzip.title"))
        self.setMinimumSize(720, 460)
        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        layout.addWidget(QLabel(
            "<b>" + t("dialog.lpzip.header") + "</b>"
        ))

        # Name
        row_name = QHBoxLayout()
        row_name.addWidget(QLabel(t("dialog.lpzip.name")))
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("MyCustomPatch")
        row_name.addWidget(self.name_input, 1)
        layout.addLayout(row_name)

        # Description
        row_desc = QHBoxLayout()
        row_desc.addWidget(QLabel(t("dialog.lpzip.description")))
        self.desc_input = QLineEdit()
        self.desc_input.setPlaceholderText(t("dialog.lpzip.desc_ph"))
        row_desc.addWidget(self.desc_input, 1)
        layout.addLayout(row_desc)

        # Hint about masks
        hint = QLabel(
            "<span style='color:#8b949e; font-size:11px;'>"
            + t("dialog.lpzip.mask_hint")
            + "</span>"
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)

        # Operations table
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([
            t("dialog.lpzip.col_target"),
            t("dialog.lpzip.col_search"),
            t("dialog.lpzip.col_replace"),
        ])
        header = self.table.horizontalHeader()
        if header is not None:
            header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumHeight(220)
        layout.addWidget(self.table, 1)

        # Table action buttons
        tbl_btns = QHBoxLayout()
        add_row = QPushButton(t("dialog.lpzip.add_row"))
        add_row.clicked.connect(self._add_row)
        tbl_btns.addWidget(add_row)
        del_row = QPushButton(t("dialog.lpzip.del_row"))
        del_row.clicked.connect(self._del_row)
        tbl_btns.addWidget(del_row)
        tbl_btns.addStretch()
        layout.addLayout(tbl_btns)

        # Save row: format + save button
        save_row = QHBoxLayout()
        save_row.addWidget(QLabel(t("dialog.lpzip.format")))
        self.format_combo = QComboBox()
        self.format_combo.addItem(".lpzip", "lpzip")
        self.format_combo.addItem(".txt", "txt")
        save_row.addWidget(self.format_combo)
        save_row.addStretch()
        save_btn = QPushButton(t("dialog.lpzip.btn_save"))
        save_btn.setStyleSheet(
            "background-color:#238636; color:white;"
            "font-weight:bold; padding:8px 20px; border-radius:6px;"
        )
        save_btn.clicked.connect(self._on_save)
        save_row.addWidget(save_btn)
        layout.addLayout(save_row)

        # Bottom: cancel
        btns = QHBoxLayout()
        btns.addStretch()
        cancel = QPushButton(t("dialog.common.cancel"))
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        layout.addLayout(btns)

        # Start with one empty row.
        self._add_row()

    def _add_row(self) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        for c in range(3):
            self.table.setItem(r, c, QTableWidgetItem(""))

    def _del_row(self) -> None:
        r = self.table.currentRow()
        if r >= 0:
            self.table.removeRow(r)
        elif self.table.rowCount() > 0:
            self.table.removeRow(self.table.rowCount() - 1)

    def _collect_sections(self) -> list[tuple[str, list[tuple[str, str]]]]:
        """Group table rows by target file, preserving first-seen order."""
        order: list[str] = []
        grouped: dict[str, list[tuple[str, str]]] = {}
        for r in range(self.table.rowCount()):
            target = self._cell(r, _COL_TARGET)
            search = self._cell(r, _COL_SEARCH)
            if not target or not search:
                continue
            if target not in grouped:
                grouped[target] = []
                order.append(target)
            grouped[target].append((search, self._cell(r, _COL_REPLACE)))
        return [(target, grouped[target]) for target in order]

    def _cell(self, row: int, col: int) -> str:
        item = self.table.item(row, col)
        return item.text().strip() if item else ""

    def _on_save(self) -> None:
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(
                self, t("dialog.common.error"),
                t("dialog.lpzip.warn_no_name"),
            )
            return
        sections = self._collect_sections()
        if not sections:
            QMessageBox.warning(
                self, t("dialog.common.error"),
                t("dialog.lpzip.warn_no_ops"),
            )
            return

        patch = build_from_sections(
            name, sections, self.desc_input.text().strip()
        )
        fmt = self.format_combo.currentData()
        ext = ".lpzip" if fmt == "lpzip" else ".txt"
        path, _ = QFileDialog.getSaveFileName(
            self, t("dialog.lpzip.btn_save"), f"{name}{ext}",
            t("dialog.lpzip.file_filter"),
        )
        if not path:
            return

        ok = (
            write_lpzip(patch, path) if fmt == "lpzip"
            else write_txt(patch, path)
        )

        if ok:
            self.saved_path = path
            self.accept()
        else:
            QMessageBox.warning(
                self, t("dialog.common.error"),
                t("dialog.lpzip.warn_write_failed", path=path),
            )
