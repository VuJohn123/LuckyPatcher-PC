"""UI tests for DownloadApkDialog — search, selection, and download."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from core.i18n import t
from ui.download_apk_dialog import DownloadApkDialog

RESULTS = [
    {"package": "com.whatsapp", "title": "WhatsApp", "icon": ""},
    {"package": "com.whatsapp.w4b", "title": "WhatsApp Business", "icon": ""},
]

INFO = {
    "title": "WhatsApp",
    "package": "com.whatsapp",
    "developer": "WhatsApp LLC",
    "version": "",
    "size": "",
    "installs": "248894382",
    "score": 4.6,
    "description": "Simple. Reliable. Private.",
}


class _FakeDownloader:
    def __init__(self, results=None, info=None):
        self.results = results if results is not None else []
        self.info = info if info is not None else {}
        self.search_calls: list[tuple] = []
        self.info_calls: list[tuple] = []

    def search_apps(self, query, source="play", limit=10):
        self.search_calls.append((query, source, limit))
        return list(self.results)

    def get_app_info(self, package, source="play"):
        self.info_calls.append((package, source))
        return dict(self.info)


@pytest.fixture
def dialog(qtbot):
    fake = _FakeDownloader(results=RESULTS, info=INFO)
    dlg = DownloadApkDialog(downloader=fake)
    qtbot.addWidget(dlg)
    return dlg, fake


# ============================================================
# Construction
# ============================================================
class TestConstruction:
    def test_has_title(self, dialog):
        dlg, _ = dialog
        assert dlg.windowTitle()

    def test_results_and_info_hidden(self, dialog):
        dlg, _ = dialog
        assert dlg.results_table.isHidden()
        assert dlg.info_text.isHidden()

    def test_download_sources(self, dialog):
        dlg, _ = dialog
        sources = [
            dlg.download_source.itemData(i)
            for i in range(dlg.download_source.count())
        ]
        assert sources == ["apkpure", "apkpure_xapk", "fdroid"]

    def test_results_table_columns(self, dialog):
        dlg, _ = dialog
        # Issue #3: results render as a 7-column table.
        assert dlg.results_table.columnCount() == 7

    def test_search_sources(self, dialog):
        dlg, _ = dialog
        sources = [
            dlg.source_combo.itemData(i)
            for i in range(dlg.source_combo.count())
        ]
        assert sources == ["play", "fdroid"]


# ============================================================
# Search
# ============================================================
class TestSearch:
    def test_populates_results(self, dialog):
        dlg, _ = dialog
        with patch.object(dlg, "_fetch_info"):
            dlg._on_search_done(0, RESULTS, "")

        assert dlg.results_table.rowCount() == 2
        assert not dlg.results_table.isHidden()
        assert dlg.search_input.text() == "com.whatsapp"
        assert dlg.selected_package() == "com.whatsapp"

    def test_worker_uses_selected_source(self, dialog, qtbot):
        dlg, fake = dialog
        with (
            patch.object(dlg, "_fetch_info"),
            qtbot.waitSignal(dlg.search_done, timeout=2000) as blocker,
        ):
            dlg._search_worker("whatsapp", "fdroid", 0)

        assert blocker.args[1] == RESULTS
        assert fake.search_calls == [("whatsapp", "fdroid", 10)]

    def test_empty_results_shows_message(self, dialog):
        dlg, _ = dialog
        dlg._on_search_done(0, [], "")
        assert dlg.results_table.rowCount() == 0
        assert dlg.search_status.text() == t(
            "app_controller.download_no_results"
        )

    def test_error_shows_message(self, dialog):
        dlg, _ = dialog
        dlg._on_search_done(0, [], "boom")
        assert "boom" in dlg.search_status.text()

    def test_stale_results_ignored(self, dialog):
        dlg, _ = dialog
        dlg._search_generation = 2
        dlg._on_search_done(1, RESULTS, "")
        assert dlg.results_table.rowCount() == 0

    def test_search_without_query_shows_hint(self, dialog):
        dlg, fake = dialog
        dlg._on_search()
        assert fake.search_calls == []
        assert dlg.search_status.text()

    def test_sync_download_source(self, dialog):
        dlg, _ = dialog
        dlg._sync_download_source("fdroid")
        assert dlg.download_source.currentData() == "fdroid"
        dlg._sync_download_source("play")
        assert dlg.download_source.currentData() == "apkpure"

    def test_editing_query_clears_selection(self, dialog):
        dlg, _ = dialog
        with patch.object(dlg, "_fetch_info"):
            dlg._on_search_done(0, RESULTS, "")
        assert dlg.selected_package() == "com.whatsapp"
        dlg._on_query_edited("whatsapp business")
        assert dlg.selected_package() == ""

    def test_new_search_clears_stale_results(self, dialog):
        dlg, _ = dialog
        with patch.object(dlg, "_fetch_info"):
            dlg._on_search_done(0, RESULTS, "")
        assert dlg.results_table.rowCount() == 2
        dlg.search_input.setText("telegram")
        with patch.object(dlg, "_search_worker"):
            dlg._on_search()
        assert dlg.results_table.rowCount() == 0


# ============================================================
# App info
# ============================================================
class TestInfo:
    def test_info_rendered(self, dialog):
        dlg, _ = dialog
        dlg._on_info_done(0, INFO, "")
        text = dlg.info_text.toPlainText()
        assert "WhatsApp LLC" in text
        assert "248894382" in text
        assert not dlg.info_text.isHidden()

    def test_missing_info(self, dialog):
        dlg, _ = dialog
        dlg._on_info_done(0, {}, "")
        assert dlg.info_text.toPlainText() == t(
            "app_controller.download_no_info"
        )

    def test_stale_info_ignored(self, dialog):
        dlg, _ = dialog
        dlg._info_generation = 2
        dlg._on_info_done(1, INFO, "")
        assert dlg.info_text.isHidden()

    def test_info_fills_selected_row(self, dialog):
        dlg, _ = dialog
        with patch.object(dlg, "_fetch_info"):
            dlg._on_search_done(0, RESULTS, "")
        dlg._on_info_done(0, INFO, "")
        # Row 0 (com.whatsapp) should now show developer + score columns.
        assert dlg.results_table.item(0, 3).text() == "WhatsApp LLC"
        assert dlg.results_table.item(0, 5).text() == "4.6"


# ============================================================
# Download
# ============================================================
class TestDownload:
    def test_emits_package_and_source(self, dialog, qtbot):
        dlg, _ = dialog
        dlg.search_input.setText("com.example.app")
        dlg.download_source.setCurrentIndex(
            dlg.download_source.findData("apkpure_xapk")
        )
        with qtbot.waitSignal(
            dlg.download_requested, timeout=1000
        ) as blocker:
            dlg._on_download()
        assert blocker.args == ["com.example.app", "apkpure_xapk", ""]

    def test_direct_url_overrides(self, dialog, qtbot):
        dlg, _ = dialog
        dlg.search_input.setText("com.example.app")
        dlg.url_input.setText("https://example.com/app.apk")
        with qtbot.waitSignal(
            dlg.download_requested, timeout=1000
        ) as blocker:
            dlg._on_download()
        assert blocker.args == [
            "", "apkpure", "https://example.com/app.apk",
        ]

    def test_selected_result_wins(self, dialog, qtbot):
        dlg, _ = dialog
        with patch.object(dlg, "_fetch_info"):
            dlg._on_search_done(0, RESULTS, "")
        dlg.search_input.setText("something else")
        with qtbot.waitSignal(
            dlg.download_requested, timeout=1000
        ) as blocker:
            dlg._on_download()
        assert blocker.args[0] == "com.whatsapp"

    def test_empty_input_does_not_emit(self, dialog):
        dlg, _ = dialog
        emitted = []
        dlg.download_requested.connect(lambda *a: emitted.append(a))
        dlg._on_download()
        assert emitted == []
        assert dlg.search_status.text()
