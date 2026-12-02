"""Download APK dialog — search stores, resolve packages, and download."""
from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
)

from core.i18n import t

# Column order for the results table (Issue #3).
_COL_APP = 0
_COL_PACKAGE = 1
_COL_VERSION = 2
_COL_DEVELOPER = 3
_COL_SIZE = 4
_COL_SCORE = 5
_COL_SOURCE = 6
_COLUMNS = 7

_SEARCH_SOURCES = (
    ("play", "app_controller.download_source_play"),
    ("fdroid", "app_controller.download_source_fdroid"),
)

_DOWNLOAD_SOURCES = (
    ("apkpure", "app_controller.download_source_apkpure"),
    ("apkpure_xapk", "app_controller.download_source_apkpure_xapk"),
    ("fdroid", "app_controller.download_source_fdroid"),
)


class DownloadApkDialog(QDialog):
    """Search Google Play / F-Droid and request an APK download."""

    search_done = pyqtSignal(int, list, str)
    info_done = pyqtSignal(int, dict, str)
    download_requested = pyqtSignal(str, str, str)

    def __init__(
        self,
        parent=None,
        downloader: Any | None = None,
        log_callback: Callable[[str], None] | None = None,
    ):
        super().__init__(parent)
        self._downloader = downloader
        self._log_callback = log_callback
        self._downloader_lock = threading.Lock()
        self._search_generation = 0
        self._info_generation = 0
        self._results: list[dict] = []

        self.setWindowTitle(t("app_controller.download_title"))
        self.setMinimumSize(680, 640)
        self._init_ui()
        self.search_done.connect(self._on_search_done)
        self.info_done.connect(self._on_info_done)

    # ============================================================
    # UI
    # ============================================================
    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(20, 20, 20, 20)

        header = QLabel(
            f"<b style='font-size:14px;'>"
            f"{t('app_controller.download_header')}</b>"
        )
        layout.addWidget(header)
        layout.addWidget(QLabel(t("app_controller.download_search_hint")))

        search_row = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            t("app_controller.download_search_placeholder")
        )
        self.search_input.returnPressed.connect(self._on_search)
        self.search_input.textEdited.connect(self._on_query_edited)
        search_row.addWidget(self.search_input)

        self.source_combo = QComboBox()
        for source_id, key in _SEARCH_SOURCES:
            self.source_combo.addItem(t(key), source_id)
        search_row.addWidget(self.source_combo)

        self.search_button = QPushButton(t("app_controller.download_search"))
        self.search_button.clicked.connect(self._on_search)
        search_row.addWidget(self.search_button)
        layout.addLayout(search_row)

        self.search_status = QLabel("")
        self.search_status.setWordWrap(True)
        layout.addWidget(self.search_status)

        self.results_table = QTableWidget(0, _COLUMNS)
        self.results_table.setHorizontalHeaderLabels([
            t("app_controller.download_col_app"),
            t("app_controller.download_col_package"),
            t("app_controller.download_col_version"),
            t("app_controller.download_col_developer"),
            t("app_controller.download_col_size"),
            t("app_controller.download_col_score"),
            t("app_controller.download_col_source"),
        ])
        vheader = self.results_table.verticalHeader()
        if vheader is not None:
            vheader.setVisible(False)
        self.results_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.results_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.results_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        hheader = self.results_table.horizontalHeader()
        if hheader is not None:
            hheader.setStretchLastSection(True)
            hheader.setSectionResizeMode(
                _COL_APP, QHeaderView.ResizeMode.Stretch
            )
        self.results_table.setMaximumHeight(180)
        self.results_table.setVisible(False)
        self.results_table.itemSelectionChanged.connect(
            self._on_selection_changed
        )
        self._results_source = "play"
        layout.addWidget(self.results_table)

        self.info_text = QTextEdit()
        self.info_text.setReadOnly(True)
        self.info_text.setMaximumHeight(170)
        self.info_text.setVisible(False)
        self.info_text.setObjectName("downloadInfoText")
        layout.addWidget(self.info_text)

        layout.addWidget(QLabel(t("app_controller.download_source")))
        self.download_source = QComboBox()
        for source_id, key in _DOWNLOAD_SOURCES:
            self.download_source.addItem(t(key), source_id)
        layout.addWidget(self.download_source)

        layout.addWidget(QLabel(t("app_controller.download_direct_url")))
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("https://example.com/app.apk")
        layout.addWidget(self.url_input)
        hint = QLabel(t("app_controller.download_direct_hint"))
        hint.setWordWrap(True)
        layout.addWidget(hint)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton(t("app_controller.cancel"))
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)

        self.download_button = QPushButton(t("app_controller.download_btn"))
        self.download_button.setStyleSheet(
            "background-color: #238636; color: white; "
            "font-weight: bold; padding: 8px 20px; border-radius: 6px;"
        )
        self.download_button.clicked.connect(self._on_download)
        buttons.addWidget(self.download_button)
        layout.addLayout(buttons)

    # ============================================================
    # SEARCH
    # ============================================================
    def _ensure_downloader(self) -> Any:
        with self._downloader_lock:
            if self._downloader is None:
                from core.apk_downloader import APKDownloader
                self._downloader = APKDownloader(
                    log_callback=self._log_callback or (lambda _msg: None)
                )
            return self._downloader

    def _on_search(self) -> None:
        query = self.search_input.text().strip()
        if not query:
            self.search_status.setText(
                t("app_controller.download_missing_input")
            )
            return

        source = str(self.source_combo.currentData() or "play")
        self._sync_download_source(source)
        self._search_generation += 1
        generation = self._search_generation
        self.search_button.setEnabled(False)
        self.search_status.setText(t("app_controller.download_searching"))
        self.results_table.setRowCount(0)
        self.results_table.setVisible(False)
        self._results = []

        threading.Thread(
            target=self._search_worker,
            args=(query, source, generation),
            daemon=True,
        ).start()

    def _search_worker(self, query: str, source: str, generation: int) -> None:
        try:
            results = self._ensure_downloader().search_apps(
                query, source=source
            )
            self.search_done.emit(generation, results, "")
        except Exception as e:
            self.search_done.emit(generation, [], str(e))

    def _on_search_done(
        self, generation: int, results: list, error: str,
    ) -> None:
        if generation != self._search_generation:
            return
        self.search_button.setEnabled(True)
        self.results_table.setRowCount(0)
        self._results = []

        if error:
            self.search_status.setText(
                t("app_controller.download_search_failed", error=error)
            )
            return
        if not results:
            self.search_status.setText(
                t("app_controller.download_no_results")
            )
            return

        self._results = list(results)
        self._results_source = str(self.source_combo.currentData() or "play")
        source_label = t(f"app_controller.download_source_{self._results_source}")
        for result in self._results:
            package = str(result.get("package") or "")
            title = str(result.get("title") or package)
            row = self.results_table.rowCount()
            self.results_table.insertRow(row)
            cells = [
                title, package, "—", "—", "—", "—", source_label,
            ]
            for col, value in enumerate(cells):
                item = QTableWidgetItem(value)
                if col == _COL_PACKAGE:
                    item.setData(Qt.ItemDataRole.UserRole, package)
                self.results_table.setItem(row, col, item)
        self.results_table.setVisible(True)
        self.search_status.setText(
            t("app_controller.download_results", count=len(self._results))
        )
        self._select_row(0)

    def _select_row(self, row: int) -> None:
        """Select a row programmatically without re-triggering selection logic."""
        if row < 0 or row >= self.results_table.rowCount():
            return
        self.results_table.selectRow(row)

    def _current_row(self) -> int:
        model = self.results_table.selectionModel()
        if model is None:
            return -1
        rows = model.selectedRows()
        return rows[0].row() if rows else -1

    def _on_query_edited(self, _text: str) -> None:
        # A hand-edited query no longer refers to the selected result.
        self.results_table.clearSelection()

    def _on_selection_changed(self) -> None:
        row = self._current_row()
        if row < 0:
            return
        item = self.results_table.item(row, _COL_PACKAGE)
        package = str(item.data(Qt.ItemDataRole.UserRole) or "") if item else ""
        if not package:
            return
        self.search_input.setText(package)
        self._fetch_info(package)

    # ============================================================
    # APP INFO
    # ============================================================
    def _fetch_info(self, package: str) -> None:
        source = str(self.source_combo.currentData() or "play")
        self._info_generation += 1
        generation = self._info_generation
        threading.Thread(
            target=self._info_worker,
            args=(package, source, generation),
            daemon=True,
        ).start()

    def _info_worker(
        self, package: str, source: str, generation: int,
    ) -> None:
        try:
            info = self._ensure_downloader().get_app_info(
                package, source=source
            )
            self.info_done.emit(generation, info or {}, "")
        except Exception as e:
            self.info_done.emit(generation, {}, str(e))

    def _on_info_done(
        self, generation: int, info: dict, error: str,
    ) -> None:
        if generation != self._info_generation:
            return
        self.info_text.setVisible(True)
        if error or not info:
            self.info_text.setText(t("app_controller.download_no_info"))
            return
        self.info_text.setText(t(
            "app_controller.download_info",
            title=info.get("title") or "—",
            package=info.get("package") or "—",
            developer=info.get("developer") or "—",
            version=info.get("version") or "—",
            size=info.get("size") or "—",
            installs=info.get("installs") or "—",
            score=info.get("score") or "—",
            description=info.get("description") or "—",
        ))
        self._fill_row_info(info)

    def _fill_row_info(self, info: dict) -> None:
        """Populate version/developer/size/score columns for the current row."""
        row = self._current_row()
        if row < 0:
            return
        values = {
            _COL_VERSION: str(info.get("version") or "—"),
            _COL_DEVELOPER: str(info.get("developer") or "—"),
            _COL_SIZE: str(info.get("size") or "—"),
            _COL_SCORE: str(info.get("score") or "—"),
        }
        for col, value in values.items():
            item = self.results_table.item(row, col)
            if item is not None:
                item.setText(value)

    # ============================================================
    # DOWNLOAD
    # ============================================================
    def selected_package(self) -> str:
        row = self._current_row()
        if row < 0:
            return ""
        item = self.results_table.item(row, _COL_PACKAGE)
        if item is None:
            return ""
        return str(item.data(Qt.ItemDataRole.UserRole) or "")

    def _on_download(self) -> None:
        source = str(self.download_source.currentData() or "apkpure")
        url = self.url_input.text().strip()
        if url:
            self.download_requested.emit("", source, url)
            return

        package = self.selected_package() or self.search_input.text().strip()
        if not package:
            self.search_status.setText(
                t("app_controller.download_missing_input")
            )
            return
        self.download_requested.emit(package, source, "")

    def _sync_download_source(self, search_source: str) -> None:
        target = "fdroid" if search_source == "fdroid" else "apkpure"
        index = self.download_source.findData(target)
        if index >= 0:
            self.download_source.setCurrentIndex(index)
