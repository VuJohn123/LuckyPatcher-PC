"""
MainWindow — UI shell cho Lucky Patcher PC.

v4 (2026):
  - Log panel RESIZABLE qua QSplitter (drag handle giữa content/log).
  - i18n integration: dùng core.i18n.t() cho các string chính.
  - Giữ collapse button cho quick toggle.
  - Drag & drop + shortcuts.
"""
from __future__ import annotations

import contextlib

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QFont, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from core.i18n import SUPPORTED_LANGUAGES, get_language_info, is_rtl, t
from core.version import VERSION

from .apk_detail_widget import APKDetailWidget
from .app_controller import AppController
from .app_list_widget import AppListWidget
from .log_widget import LogWidget
from .switches_panel import SwitchesPanel
from .toolbox_menu import ToolboxMenu


class _ExternalMCPProc:
    """Sentinel stand-in for an MCP server already listening on the port.

    When a previous run (or another process) is already serving the MCP
    endpoint we cannot ``terminate()`` it — we don't own the process. This
    sentinel keeps the running-state bookkeeping consistent so Stop actually
    clears the handle instead of leaving a dead `_mcp_proc = None` that makes
    Start/Stop loop forever.
    """

    def poll(self) -> None:
        return None  # pretend still running

    def terminate(self) -> None:
        pass  # we don't own it; nothing to terminate


class MainWindow(QMainWindow):

    # Worker → UI thread marshalling for the tools update check (Issue #2).
    _tools_updates_ready = pyqtSignal(list)
    _tools_applied = pyqtSignal(list)
    # Worker → UI thread log marshalling. Worker threads MUST NOT touch Qt
    # widgets directly (that caused a 0xC0000005 access violation on "Update
    # All"); they emit here and the UI thread appends to the log.
    _tools_log = pyqtSignal(str)
    # Worker → UI thread marshalling for the online update check (WS5).
    _updates_checked = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self._apply_title_and_icon()

        # Responsive sizing
        screen = QApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            w = min(1280, int(avail.width() * 0.92))
            h = min(820, int(avail.height() * 0.92))
            self.resize(w, h)
            self.setMinimumSize(900, 600)
        else:
            self.resize(1280, 820)

        self.setAcceptDrops(True)

        self.controller = AppController(self)
        self._mcp_proc = None
        self._build_ui()
        self._apply_language_direction(self.controller.get_language())
        self._wire_controller()
        self._wire_toolbox()
        self._install_shortcuts()
        self._tools_updates_ready.connect(self._tools_update_done)
        self._tools_applied.connect(self._tools_apply_done)
        self._tools_log.connect(self._on_log)
        self._updates_checked.connect(self._on_updates_checked)

        self._on_log(t("main_window.startup_log", version=VERSION))
        self._on_log(t("main_window.ready_log"))
        self.controller.load_device_apps()
        self._update_apps_empty_state()
        self._refresh_device_gate()
        self._startup_update_check()

    def _startup_update_check(self) -> None:
        """Cached, non-blocking online check at launch (WS5).

        Uses the 12h cache so a normal launch does not hit the network; only
        logs when something new is actually available.
        """
        import threading

        def _worker():
            try:
                from core.update_checker import check_online

                result = check_online(
                    force=False, log_callback=lambda _m: None
                )
                if result.has_updates:
                    self._updates_checked.emit(result)
            except Exception:  # noqa: BLE001 - never block startup
                pass

        threading.Thread(target=_worker, daemon=True).start()

    # ============================================================
    # TITLE / ICON
    # ============================================================
    def _title_text(self) -> str:
        """Window title with the concrete version (e.g. ``5.3.0``)."""
        base = t("main_window.title")
        # The i18n title carries a ``{version}`` placeholder; substitute the
        # real version. Fall back gracefully if a locale lacks the placeholder.
        if "{version}" in base:
            return base.format(version=VERSION)
        return f"{base} {VERSION}"

    def _apply_title_and_icon(self) -> None:
        self.setWindowTitle(self._title_text())
        try:
            from .app_icon import make_icon

            self.setWindowIcon(make_icon())
        except Exception:  # pragma: no cover - icon is cosmetic
            pass

    # ============================================================
    # UI CONSTRUCTION
    # ============================================================
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_sidebar())

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        right_layout.addWidget(self._build_toolbar())
        right_layout.addWidget(self._build_progress_panel())

        self.switches_panel = SwitchesPanel(
            self.controller.iap_manager
        )
        right_layout.addWidget(self.switches_panel)

        # Stacked pages
        self.stacked = QStackedWidget()
        self.stacked.addWidget(self._build_apps_page())
        self.stacked.addWidget(self._build_detail_page())
        self.tools_page = self._build_tools_page()
        self.stacked.addWidget(self.tools_page)
        self.stacked.addWidget(self._build_settings_page())

        # === SPLITTER giữa content và log (RESIZABLE) ===
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setObjectName("mainSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(4)
        splitter.addWidget(self.stacked)
        splitter.addWidget(self._build_log_panel())
        splitter.setStretchFactor(0, 4)   # content chiếm 4/5
        splitter.setStretchFactor(1, 1)   # log chiếm 1/5
        splitter.setSizes([600, 150])     # initial size

        self.main_splitter = splitter
        right_layout.addWidget(splitter, 1)

        root.addWidget(right, 1)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage(t("status.ready"))

    # ------------------------------------------------------------
    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(8, 20, 8, 20)
        layout.setSpacing(6)

        logo = QLabel(t("sidebar.logo"))
        logo.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        logo.setStyleSheet("color: #58a6ff; padding: 12px 8px;")
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(logo)
        layout.addSpacing(20)

        self.btn_apps = QPushButton(t("sidebar.apps"))
        self.btn_apps.setCheckable(True)
        self.btn_apps.setChecked(True)
        self.btn_apps.setAutoExclusive(True)

        self.btn_detail = QPushButton(t("sidebar.detail"))
        self.btn_detail.setCheckable(True)
        self.btn_detail.setAutoExclusive(True)

        self.btn_tools = QPushButton(t("sidebar.tools"))
        self.btn_tools.setCheckable(True)
        self.btn_tools.setAutoExclusive(True)

        self.btn_settings = QPushButton(t("sidebar.settings"))
        self.btn_settings.setCheckable(True)
        self.btn_settings.setAutoExclusive(True)

        layout.addWidget(self.btn_apps)
        layout.addWidget(self.btn_detail)
        layout.addWidget(self.btn_tools)
        layout.addWidget(self.btn_settings)
        layout.addStretch()

        version = QLabel(t("sidebar.version"))
        version.setStyleSheet("color: #484f58; font-size: 11px;")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(version)

        self.btn_apps.clicked.connect(
            lambda: self._set_page(0)
        )
        self.btn_detail.clicked.connect(
            lambda: self._set_page(1)
        )
        self.btn_tools.clicked.connect(
            lambda: self._set_page(2)
        )
        self.btn_settings.clicked.connect(
            lambda: self._set_page(3)
        )
        return sidebar

    def _set_page(self, index: int) -> None:
        """Switch stacked page and keep sidebar highlight in sync.

        Previously the page changed without touching the sidebar buttons, so
        navigating via "back" or via the controller left a stale highlight.
        """
        self.stacked.setCurrentIndex(index)
        for idx, btn in enumerate(
            (
                self.btn_apps,
                self.btn_detail,
                self.btn_tools,
                self.btn_settings,
            )
        ):
            btn.setChecked(idx == index)

    # ------------------------------------------------------------
    def _build_toolbar(self) -> QToolBar:
        tb = QToolBar()
        tb.setObjectName("mainToolbar")
        tb.setMovable(False)
        tb.setIconSize(QSize(18, 18))
        # Ensure Toolbox button never gets clipped on narrow windows
        tb.setMinimumWidth(860)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(
            t("toolbar.search_placeholder")
        )
        # Let the search field shrink first when the window is narrow, so
        # the action buttons stay visible instead of collapsing into the
        # toolbar overflow menu.
        self.search_edit.setMinimumWidth(160)
        self.search_edit.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.search_edit.textChanged.connect(
            lambda _: self._filter_apps()
        )
        tb.addWidget(self.search_edit)

        self.filter_combo = QComboBox()
        self.filter_combo.addItems([
            t("toolbar.filter_all"),
            t("toolbar.filter_license"),
            t("toolbar.filter_ads"),
            t("toolbar.filter_custom"),
            t("toolbar.filter_system"),
        ])
        # Size to a fixed content length rather than the longest localized
        # item ("Kiểm tra License"), which alone consumed 268px.
        self.filter_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.filter_combo.setMinimumContentsLength(9)
        self.filter_combo.currentTextChanged.connect(
            lambda _: self._filter_apps()
        )
        tb.addWidget(self.filter_combo)
        tb.addSeparator()

        self.btn_browse = QPushButton(t("toolbar.browse"))
        self.btn_browse.clicked.connect(self._on_browse_clicked)
        tb.addWidget(self.btn_browse)

        self.btn_download = QPushButton(t("toolbar.download"))
        self.btn_download.clicked.connect(self._on_download_clicked)
        tb.addWidget(self.btn_download)

        # Language selector
        self.lang_combo = QComboBox()
        for code in SUPPORTED_LANGUAGES:
            info = get_language_info(code)
            if info is not None:
                self.lang_combo.addItem(info.native_name, code)
        current_lang = self.controller.get_language()
        index = self.lang_combo.findData(current_lang)
        self.lang_combo.setCurrentIndex(index if index >= 0 else 0)
        self.lang_combo.currentIndexChanged.connect(self._on_language_changed)
        self.lang_combo.setFixedWidth(170)
        tb.addWidget(self.lang_combo)

        # UI mode selector — Beginner / Safe / Advanced progressive disclosure
        self.mode_combo = QComboBox()
        self.mode_combo.setToolTip(t("ui_mode.tooltip"))
        self.mode_combo.setFixedWidth(120)
        self._populate_mode_combo()
        self.mode_combo.currentIndexChanged.connect(self._on_ui_mode_changed)
        tb.addWidget(self.mode_combo)

        self.btn_workspace = QPushButton(t("toolbar.workspace"))
        self.btn_workspace.clicked.connect(self._on_workspace_clicked)
        tb.addWidget(self.btn_workspace)

        self.btn_reload = QPushButton(t("toolbar.reload"))
        self.btn_reload.clicked.connect(self._on_reload_clicked)
        tb.addWidget(self.btn_reload)

        tb.addSeparator()

        self.btn_toolbox = QPushButton(t("toolbar.toolbox"))
        self.btn_toolbox.clicked.connect(self._on_toolbox_clicked)
        tb.addWidget(self.btn_toolbox)

        return tb

    # ------------------------------------------------------------
    def _build_progress_panel(self) -> QWidget:
        container = QWidget()
        container.setObjectName("progressContainer")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(4)

        self.step_label = QLabel("")
        self.step_label.setStyleSheet(
            "color: #58a6ff; font-size: 11px; font-weight: bold;"
        )
        layout.addWidget(self.step_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(8)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)

        container.setVisible(False)
        self.progress_container = container
        return container

    # ------------------------------------------------------------
    def _build_apps_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        self.app_list = AppListWidget()
        self.app_list.app_context_menu_requested.connect(
            self._on_app_context_menu
        )
        self.app_list.app_action_requested.connect(
            self._on_app_action
        )
        self.app_list.itemDoubleClicked.connect(
            self._on_app_double_click
        )
        layout.addWidget(self.app_list)

        # Empty-state panel: shown instead of a blank list when no device is
        # connected, with a one-click path to the ADB connect wizard.
        self.apps_empty_panel = self._build_apps_empty_panel()
        self.apps_empty_panel.setVisible(False)
        layout.addWidget(self.apps_empty_panel)
        return page

    def _build_apps_empty_panel(self) -> QWidget:
        from PyQt6.QtCore import Qt as _Qt

        panel = QWidget()
        panel.setObjectName("appsEmptyPanel")
        panel.setStyleSheet(
            "QWidget#appsEmptyPanel { background:#0d1117;"
            " border:1px dashed #30363d; border-radius:10px; }"
        )
        v = QVBoxLayout(panel)
        v.setContentsMargins(24, 24, 24, 24)
        v.setSpacing(10)
        v.addStretch()

        title = QLabel(t("app_list.empty_title"))
        title.setAlignment(_Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(
            "color:#f0f6fc; font-size:15px; font-weight:600;"
            " background:transparent;"
        )
        v.addWidget(title)

        hint = QLabel(t("app_list.empty_hint"))
        hint.setAlignment(_Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#8b949e; background:transparent;")
        v.addWidget(hint)

        setup = QPushButton(t("app_list.empty_setup"))
        setup.setStyleSheet(
            "QPushButton { background:#1f6feb; color:white; border:none;"
            " border-radius:6px; padding:8px 16px; font-weight:600; }"
            "QPushButton:hover { background:#388bfd; }"
        )
        setup.clicked.connect(self._on_open_device_connect)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(setup)
        row.addStretch()
        v.addLayout(row)
        v.addStretch()
        return panel

    def _on_open_device_connect(self) -> None:
        from .device_connect_dialog import DeviceConnectDialog

        dlg = DeviceConnectDialog(self)
        dlg.devices_connected.connect(
            lambda _count: self.controller.load_device_apps()
        )
        dlg.exec()
        self._update_apps_empty_state()

    def _update_apps_empty_state(self) -> None:
        """Toggle the empty-state panel based on whether any apps are listed."""
        panel = getattr(self, "apps_empty_panel", None)
        if panel is None:
            return
        empty = self.app_list.count() == 0
        panel.setVisible(empty)
        self.app_list.setVisible(not empty)

    def _build_detail_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        back_bar = QWidget()
        back_bar.setStyleSheet(
            "background-color: #161b22;"
            "border-bottom: 1px solid #30363d;"
        )
        back_layout = QHBoxLayout(back_bar)
        back_layout.setContentsMargins(12, 6, 12, 6)

        back_btn = QPushButton(t("detail.back"))
        back_btn.setFixedHeight(28)
        back_btn.setStyleSheet(
            "QPushButton {"
            "  background: transparent; color: #58a6ff;"
            "  border: none; font-weight: bold;"
            "  text-align: left; padding: 4px 8px;"
            "}"
            "QPushButton:hover { color: #79c0ff; }"
        )
        back_btn.clicked.connect(
            lambda: self._set_page(0)
        )
        back_layout.addWidget(back_btn)
        back_layout.addStretch()
        layout.addWidget(back_bar)

        self.apk_detail = APKDetailWidget()
        self.apk_detail.patch_action_requested.connect(
            self._on_detail_action
        )
        self.apk_detail.rebuild_requested.connect(
            self._on_rebuild_clicked
        )
        self.apk_detail.menu_of_patches_requested.connect(
            self._on_menu_of_patches_clicked
        )
        self.apk_detail.recommendations_requested.connect(
            self._on_show_recommendations
        )
        layout.addWidget(self.apk_detail, 1)
        return page

    def _build_tools_page(self) -> QWidget:
        from PyQt6.QtWidgets import (
            QAbstractItemView,
            QGridLayout,
            QHeaderView,
            QScrollArea,
            QTableWidget,
        )

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)

        title = QLabel(t("main_window.tools_title"))
        title.setStyleSheet("color: #f0f6fc;")
        layout.addWidget(title)

        desc = QLabel(t("main_window.tools_placeholder"))
        desc.setStyleSheet("color: #8b949e; font-size: 12px;")
        desc.setWordWrap(True)
        layout.addWidget(desc)

        # === Java tools table (Issue #2): name / installed / latest / status ===
        tools_header = QHBoxLayout()
        tools_header.addWidget(QLabel(
            f"<b style='color:#58a6ff;'>{t('toolbox_menu.tools')}</b>"
        ))
        tools_header.addStretch()
        self.btn_check_tools = QPushButton(t("main_window.tools_check_updates"))
        self.btn_check_tools.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_check_tools.setStyleSheet(
            "QPushButton {"
            "  background-color: #21262d; color: #c9d1d9;"
            "  border: 1px solid #30363d; border-radius: 6px;"
            "  padding: 6px 14px;"
            "}"
            "QPushButton:hover { border-color: #58a6ff; color: #f0f6fc; }"
        )
        self.btn_check_tools.clicked.connect(self._on_check_tools_updates)
        tools_header.addWidget(self.btn_check_tools)

        self.btn_update_tools = QPushButton(t("main_window.tools_update_all"))
        self.btn_update_tools.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_update_tools.setStyleSheet(
            "QPushButton {"
            "  background-color: #238636; color: #ffffff;"
            "  border: 1px solid #2ea043; border-radius: 6px;"
            "  padding: 6px 14px;"
            "}"
            "QPushButton:hover { border-color: #3fb950; }"
            "QPushButton:disabled { background-color: #21262d; color: #6e7681; }"
        )
        self.btn_update_tools.clicked.connect(self._on_apply_tools_updates)
        tools_header.addWidget(self.btn_update_tools)
        layout.addLayout(tools_header)

        self.tools_table = QTableWidget(0, 4)
        self.tools_table.setHorizontalHeaderLabels([
            t("main_window.tools_col_tool"),
            t("main_window.tools_col_installed"),
            t("main_window.tools_col_latest"),
            t("main_window.tools_col_status"),
        ])
        vheader = self.tools_table.verticalHeader()
        if vheader is not None:
            vheader.setVisible(False)
        self.tools_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.tools_table.setSelectionMode(
            QAbstractItemView.SelectionMode.NoSelection
        )
        hheader = self.tools_table.horizontalHeader()
        if hheader is not None:
            hheader.setStretchLastSection(True)
            hheader.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tools_table.setMaximumHeight(130)
        self.tools_table.setStyleSheet(
            "QTableWidget {"
            "  background-color: #0d1117; color: #c9d1d9;"
            "  border: 1px solid #30363d; border-radius: 6px;"
            "  gridline-color: #21262d;"
            "}"
            "QHeaderView::section {"
            "  background-color: #161b22; color: #8b949e;"
            "  border: none; border-bottom: 1px solid #30363d;"
            "  padding: 4px 8px; font-size: 11px;"
            "}"
        )
        layout.addWidget(self.tools_table)
        self._populate_tools_table()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        body.setStyleSheet(
            "QWidget#toolsBody { background-color: #0d1117; }"
        )
        body.setObjectName("toolsBody")
        grid = QGridLayout(body)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)

        # (icon, i18n key, handler, section key)
        self._tools_items: list[tuple[QLabel | QPushButton, str, str | None]] = []
        sections: list[tuple[str, list[tuple]]] = [
            ("toolbox_menu.batch_operations", [
                ("💳", "toolbox_menu.remove_iap", self._on_iap_manager),
            ]),
            ("toolbox_menu.tools", [
                ("🔧", "toolbox_menu.install_busybox",
                 lambda: self._on_system_tool("install_busybox")),
                ("🧹", "toolbox_menu.clear_dalvik",
                 lambda: self._on_system_tool("clear_dalvik")),
                ("📲", "toolbox_menu.move_to_system",
                 lambda: self._on_system_tool("move_system")),
                ("🛡️", "toolbox_menu.force_root_check",
                 lambda: self._on_system_tool("force_root_check")),
            ]),
            ("toolbox_menu.download_patches", [
                ("🔗", "toolbox_menu.download_patch_url",
                 self._on_download_patch_url),
                ("🔎", "toolbox_menu.search_community",
                 self._on_search_community),
                ("📥", "toolbox_menu.import_lpzip", self._on_import_lpzip),
                ("🧾", "toolbox_menu.lpzip_builder", self._on_lpzip_builder),
                ("🗂️", "toolbox_menu.bootlist_manager",
                 self._on_bootlist_manager),
            ]),
            ("settings.title", [
                ("📤", "toolbox_menu.export_settings", self._on_export_settings),
                ("📥", "toolbox_menu.import_settings", self._on_import_settings),
                ("🤖", "main_window.mcp_start", self._on_start_mcp),
            ]),
        ]

        row = 0
        for section_key, items in sections:
            header = QLabel(t(section_key))
            header.setStyleSheet(
                "color: #58a6ff; font-size: 12px; font-weight: bold;"
                " padding-top: 6px;"
            )
            self._tools_items.append((header, section_key, None))
            grid.addWidget(header, row, 0, 1, 3)
            row += 1
            for icon, key, handler in items:
                btn = QPushButton(f"{icon}  {t(key)}")
                btn.setStyleSheet(
                    "QPushButton {"
                    "  background-color: #161b22; color: #c9d1d9;"
                    "  border: 1px solid #30363d; border-radius: 6px;"
                    "  padding: 10px 14px; text-align: left;"
                    "}"
                    "QPushButton:hover { border-color: #58a6ff;"
                    "  background-color: #1f6feb33; }"
                )
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setMinimumHeight(40)
                btn.clicked.connect(handler)
                self._tools_items.append((btn, key, icon))
                grid.addWidget(btn, row, 0, 1, 3)
                row += 1

        grid.setRowStretch(row, 1)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        return page

    # ------------------------------------------------------------
    def _build_settings_page(self) -> QWidget:
        """Settings page (Appearance / MCP Server / Configuration).

        Organized as one group box per section inside ``SettingsPage``; this
        method only wires the page's signals to MainWindow behaviour so the
        widget itself stays free of global side effects.
        """
        from core.settings_io import read_active_config

        from .settings_page import SettingsPage

        self.settings_page = SettingsPage(read_active_config())
        self.settings_page.appearance_changed.connect(self._on_appearance_changed)
        self.settings_page.config_changed.connect(self._on_settings_config_changed)
        self.settings_page.mcp_action.connect(self._on_settings_mcp_action)

        # Reflect the persisted appearance in the widgets straight away.
        ui_cfg = read_active_config().get("ui", {})
        self.settings_page.set_appearance(
            int(ui_cfg.get("font_size", 14)),
            ui_cfg.get("font_family"),
        )
        self.settings_page.set_mcp_running(self._mcp_is_running())
        return self.settings_page

    def _on_appearance_changed(self, font_size: int, font_family: str) -> None:
        """Apply + persist the base font size / family for the whole UI."""
        from core.settings_io import update_config_values

        app = QApplication.instance()
        if isinstance(app, QApplication):
            from ui.styles import build_stylesheet

            theme = self._current_theme()
            app.setStyleSheet(
                build_stylesheet(font_size, theme, font_family)
            )
            app.setFont(QFont(font_family, font_size))

        ok, msg, warnings = update_config_values(
            {"ui": {"font_size": font_size, "font_family": font_family}}
        )
        if ok:
            self._on_log(t("settings.appearance_applied"))
            self.status_bar.showMessage(t("settings.appearance_applied"))
        else:
            QMessageBox.warning(
                self,
                t("settings.title"),
                t("settings.config_save_failed", reason=msg),
            )

    def _on_settings_config_changed(self, updates: dict) -> None:
        """Persist config edits from the in-app editor (no file editing)."""
        from core.settings_io import read_active_config, update_config_values

        # A reload request: rebuild the tree from the on-disk config.
        if updates.get("__reload__"):
            self.settings_page.reload_config(read_active_config())
            return

        ok, msg, warnings = update_config_values(updates)
        if ok:
            if warnings:
                self._on_log(
                    t("settings.config_saved_warnings", count=len(warnings))
                )
            self._on_log(t("settings.config_saved"))
            self.status_bar.showMessage(t("settings.config_saved"))
            # Reflect any appearance change immediately.
            ui_cfg = read_active_config().get("ui", {})
            self.settings_page.set_appearance(
                int(ui_cfg.get("font_size", 14)),
                ui_cfg.get("font_family"),
            )
            self._on_appearance_changed(
                int(ui_cfg.get("font_size", 14)),
                ui_cfg.get("font_family") or "Segoe UI",
            )
        else:
            QMessageBox.warning(
                self,
                t("settings.title"),
                t("settings.config_save_failed", reason=msg),
            )

    def _on_settings_mcp_action(self, action: str) -> None:
        """Start / stop / refresh the MCP server from the Settings page."""
        if action == "start":
            self._on_start_mcp()
        elif action == "stop":
            self._on_stop_mcp()
        # refresh: re-poll the real process state into the page.
        self.settings_page.set_mcp_running(self._mcp_is_running())

    def _mcp_is_running(self) -> bool:
        proc = getattr(self, "_mcp_proc", None)
        return proc is not None and proc.poll() is None

    def _on_stop_mcp(self) -> None:
        proc = getattr(self, "_mcp_proc", None)
        if proc is None or proc.poll() is not None:
            self._mcp_proc = None
            self._on_log(t("mcp.server_stopped"))
            if hasattr(self, "settings_page"):
                self.settings_page.set_mcp_running(False)
            return
        with contextlib.suppress(Exception):
            proc.terminate()
        self._mcp_proc = None
        self._on_log(t("mcp.server_stopped"))
        self.status_bar.showMessage(t("mcp.server_stopped"))
        if hasattr(self, "settings_page"):
            self.settings_page.set_mcp_running(False)

    def _current_theme(self) -> str:
        try:
            from core.settings_io import read_active_config

            return read_active_config().get("ui", {}).get("theme", "dark")
        except Exception:  # noqa: BLE001
            return "dark"

    # ------------------------------------------------------------
    def _populate_tools_table(self) -> None:
        """Fill the tools table with installed/latest status per tool.

        Initial pass is cheap (no subprocess, no network): it only checks
        whether each JAR is present. The "Check Updates" button runs the
        version comparison (which spawns ``java --version`` and hits the
        GitHub API) off the UI thread.
        """
        from PyQt6.QtWidgets import QTableWidgetItem

        from core import tool_setup

        table = self.tools_table
        table.setRowCount(0)
        for spec in tool_setup.TOOL_SPECS:
            row = table.rowCount()
            table.insertRow(row)
            installed = tool_setup.is_installed(spec)
            name_item = QTableWidgetItem(spec.key)
            inst_item = QTableWidgetItem(
                "✓" if installed else "—"
            )
            latest_item = QTableWidgetItem("—")
            status_item = QTableWidgetItem(
                t("main_window.tools_status_ok")
                if installed
                else t("main_window.tools_status_missing")
            )
            table.setItem(row, 0, name_item)
            table.setItem(row, 1, inst_item)
            table.setItem(row, 2, latest_item)
            table.setItem(row, 3, status_item)

    def _on_check_tools_updates(self) -> None:
        from core import tool_setup

        self.btn_check_tools.setEnabled(False)
        self._tools_error = ""
        self._on_log(t("main_window.tools_checking"))

        def _worker():
            from core import tool_updater

            tools_dir = str(tool_setup.tools_root())
            try:
                updates = tool_updater.check_all_updates(
                    tools_dir, log_callback=lambda _m: None
                )
                # Auto-update: install new tool versions when opted in.
                if updates and tool_updater.auto_update_enabled():
                    for info in updates:
                        tool_updater.apply_tool_update(
                            info, tools_dir,
                            log_callback=self._tools_log.emit,
                        )
                    updates = []  # refreshed; nothing left to flag
            except Exception as e:  # pragma: no cover - defensive
                self._tools_error = str(e)
                updates = []
            self._tools_updates_ready.emit(updates)

        import threading

        threading.Thread(target=_worker, daemon=True).start()

    def _tools_update_done(self, updates: list) -> None:
        """Apply update-check results to the table (runs on the UI thread)."""
        from PyQt6.QtWidgets import QTableWidgetItem

        from core import tool_setup, tool_updater

        self.btn_check_tools.setEnabled(True)
        error = getattr(self, "_tools_error", "")
        if error:
            # Edge case: surface the raw reason without a dedicated key.
            self._on_log(f"[!] Update check failed: {error}")
        update_map = {u.name: u for u in updates}

        # Rebuild rows with version detail from the updater registry.
        table = self.tools_table
        table.setRowCount(0)
        for name, cfg in tool_updater._TOOL_REGISTRY.items():
            jar = tool_setup.tool_path(name)
            installed_ver = (
                tool_updater._detect_local_version(
                    jar, cfg
                ) if jar.exists() else ""
            )
            info = update_map.get(name)
            latest_ver = info.latest if info else ""
            if not jar.exists():
                status = t("main_window.tools_status_missing")
            elif info is not None:
                status = t("main_window.tools_status_update")
            elif installed_ver:
                status = t("main_window.tools_status_ok")
            else:
                status = t("main_window.tools_status_unknown")

            row = table.rowCount()
            table.insertRow(row)
            table.setItem(row, 0, QTableWidgetItem(name))
            table.setItem(row, 1, QTableWidgetItem(installed_ver or "—"))
            table.setItem(row, 2, QTableWidgetItem(latest_ver or "—"))
            table.setItem(row, 3, QTableWidgetItem(status))

        if updates:
            self._on_log(
                t("main_window.tools_updates_found", count=len(updates))
            )
        else:
            self._on_log(t("main_window.tools_up_to_date"))

    def _on_apply_tools_updates(self) -> None:
        """Download + install every available tool update (background)."""
        from core import tool_setup

        self.btn_update_tools.setEnabled(False)
        self._tools_error = ""
        self._on_log(t("main_window.tools_updating"))

        def _worker():
            from core import tool_updater

            tools_dir = str(tool_setup.tools_root())
            applied: list[str] = []
            try:
                updates = tool_updater.check_all_updates(
                    tools_dir, log_callback=lambda _m: None
                )
                for info in updates:
                    if tool_updater.apply_tool_update(
                        info, tools_dir, log_callback=self._tools_log.emit
                    ):
                        applied.append(info.name)
            except Exception as e:  # pragma: no cover - defensive
                self._tools_error = str(e)
            self._tools_applied.emit(applied)

        import threading

        threading.Thread(target=_worker, daemon=True).start()

    def _tools_apply_done(self, applied: list) -> None:
        """Re-enable the button, report, then refresh the table."""
        self.btn_update_tools.setEnabled(True)
        error = getattr(self, "_tools_error", "")
        if error:
            # Edge case: surface the raw reason without a dedicated key.
            self._on_log(f"[!] Update failed: {error}")
        if applied:
            self._on_log(
                t("main_window.tools_applied", count=len(applied))
            )
        else:
            self._on_log(t("main_window.tools_up_to_date"))
        # Re-run the check so the table reflects the new installed versions.
        self._on_check_tools_updates()

    # ------------------------------------------------------------
    def _build_log_panel(self) -> QWidget:
        """
        Log panel giờ là 1 QWidget trong QSplitter — resizable
        bằng cách kéo handle giữa content và log.
        """
        container = QWidget()
        container.setObjectName("logContainer")
        container.setMinimumHeight(60)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Header
        header = QWidget()
        header.setObjectName("logHeader")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(12, 4, 8, 4)
        h_layout.setSpacing(8)

        title = QLabel(t("log_panel.title"))
        title.setStyleSheet(
            "color: #8b949e; font-size: 11px; font-weight: bold;"
        )
        h_layout.addWidget(title)
        h_layout.addStretch()

        self.btn_clear_log = QPushButton(t("log_panel.clear"))
        self.btn_clear_log.setFixedSize(52, 22)
        self.btn_clear_log.setStyleSheet("""
            QPushButton {
                background: transparent; color: #8b949e;
                border: 1px solid #30363d; border-radius: 4px;
                font-size: 10px; padding: 2px 8px;
            }
            QPushButton:hover { color: #f0f6fc; border-color: #58a6ff; }
        """)
        self.btn_clear_log.clicked.connect(self._clear_log)
        h_layout.addWidget(self.btn_clear_log)

        # Collapse button (vẫn giữ để quick toggle)
        self.btn_collapse_log = QPushButton("⤓")
        self.btn_collapse_log.setFixedSize(24, 22)
        self.btn_collapse_log.setStyleSheet("""
            QPushButton {
                background: transparent; color: #8b949e;
                border: none; font-size: 12px; font-weight: bold;
            }
            QPushButton:hover { color: #58a6ff; }
        """)
        self.btn_collapse_log.setToolTip(
            t("log_panel.expand_tooltip")
        )
        self.btn_collapse_log.clicked.connect(
            self._toggle_collapse_log
        )
        h_layout.addWidget(self.btn_collapse_log)

        layout.addWidget(header)

        self.log = LogWidget()
        self.log.setMinimumHeight(40)
        layout.addWidget(self.log)

        return container

    # ============================================================
    # WIRING
    # ============================================================
    def _wire_controller(self) -> None:
        self.controller.log_message.connect(self._on_log)
        self.controller.status_message.connect(self._on_status)
        self.controller.analysis_ready.connect(self._on_analysis_ready)
        self.controller.progress_update.connect(self._on_progress)
        self.controller.progress_hide.connect(self._hide_progress)
        self.controller.show_detail_page.connect(
            self._show_detail_page
        )
        self.controller.step_update.connect(self._on_step_update)
        self.controller.safety_prompt_requested.connect(
            self._on_safety_prompt
        )
        self.controller.compatible_patches_ready.connect(
            self._on_compatible_patches
        )
        self.controller.recommendations_ready.connect(
            self._on_recommendations_ready
        )

    def _wire_toolbox(self) -> None:
        self.toolbox = ToolboxMenu(self)
        self.toolbox.clone_requested.connect(
            self.controller._open_clone_dialog
        )
        self.toolbox.iap_manager_requested.connect(
            self._on_iap_manager
        )
        self.toolbox.download_patch_requested.connect(
            self._on_download_patch
        )
        self.toolbox.system_tool_requested.connect(
            self._on_system_tool
        )
        self.toolbox.patch_requested.connect(
            self._on_system_patch
        )
        self.toolbox.check_updates_requested.connect(
            self._on_check_updates
        )

    def _on_check_updates(self) -> None:
        """Manual "Check for updates" — version + remote patch index (WS5)."""
        import threading

        self._on_log(t("main_window.updates_checking"))

        def _worker():
            from core.update_checker import check_online

            result = check_online(
                force=True, log_callback=lambda _m: None
            )
            self._updates_checked.emit(result)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_updates_checked(self, result) -> None:
        if getattr(result, "error", ""):
            self._on_log(
                t("main_window.updates_check_failed",
                  reason=result.error)
            )
            self.status_bar.showMessage(t("main_window.updates_check_failed",
                                          reason=result.error))
            return
        if result.new_version is not None:
            self._on_log(
                t("main_window.updates_new_version",
                  version=result.new_version.version)
            )
        if result.new_patches:
            self._on_log(
                t("main_window.updates_new_patches",
                  count=len(result.new_patches))
            )
        if not result.has_updates:
            self._on_log(t("main_window.updates_up_to_date"))
            self.status_bar.showMessage(t("main_window.updates_up_to_date"))
            return

        # Report+Warn: notify via dialog, opt-in — never silent auto-apply.
        from PyQt6.QtWidgets import QMessageBox
        title = t("main_window.updates_available_title")
        lines = []
        if result.new_version is not None:
            lines.append(
                t("main_window.updates_new_version",
                  version=result.new_version.version)
            )
        if result.new_patches:
            lines.append(
                t("main_window.updates_new_patches",
                  count=len(result.new_patches))
            )
            for p in result.new_patches:
                lines.append(
                    f"  • {p.get('name', '?')}: {p.get('installed', '?')} → "
                    f"{p.get('latest', '?')}"
                )
        body = "\n".join(lines)
        reply = QMessageBox.question(
            self,
            title,
            body,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._on_log(
                "Updates: user opted in — opened Tools page for manual review."
            )
            # User explicitly opted in — open the tools page so they can
            # review and apply each update manually (never silent auto-apply).
            self.stacked.setCurrentWidget(self.tools_page)
        else:
            self._on_log("Updates: user declined to apply updates.")
        self.status_bar.showMessage(t("main_window.updates_new_patches",
                                      count=len(result.new_patches)
                                      if result.new_patches else 0))

    def _install_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+O"), self, self._on_browse_clicked)
        QShortcut(QKeySequence("Ctrl+D"), self, self._on_download_clicked)
        QShortcut(QKeySequence("Ctrl+W"), self, self._on_workspace_clicked)
        QShortcut(QKeySequence("Ctrl+L"), self, self._clear_log)
        QShortcut(QKeySequence("F5"), self, self._on_reload_clicked)
        QShortcut(QKeySequence("Esc"), self, self._on_escape)
        QShortcut(
            QKeySequence("Ctrl+F"), self,
            lambda: self.search_edit.setFocus(),
        )
        QShortcut(QKeySequence("Ctrl+T"), self, self._on_toolbox_clicked)
        QShortcut(QKeySequence("Ctrl+J"), self,
                  self._toggle_collapse_log)

    # ============================================================
    # EVENT HANDLERS
    # ============================================================
    def _apply_language_direction(self, lang: str) -> None:
        app = QApplication.instance()
        if not isinstance(app, QApplication):
            return
        app.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft
            if is_rtl(lang)
            else Qt.LayoutDirection.LeftToRight
        )

    def _on_browse_clicked(self) -> None:
        self.controller.browse_apk()

    def _on_download_clicked(self) -> None:
        self.controller.download_apk_dialog()

    def _on_language_changed(self, index: int) -> None:
        lang = str(self.lang_combo.itemData(index) or "")
        if not lang:
            return
        self.controller.set_language(lang)
        self._apply_language_direction(lang)
        # Update UI text
        self._apply_title_and_icon()
        self.btn_apps.setText(t("sidebar.apps"))
        self.btn_detail.setText(t("sidebar.detail"))
        self.btn_tools.setText(t("sidebar.tools"))
        self.btn_settings.setText(t("sidebar.settings"))
        self.search_edit.setPlaceholderText(t("toolbar.search_placeholder"))
        self.filter_combo.clear()
        self.filter_combo.addItems([
            t("toolbar.filter_all"),
            t("toolbar.filter_license"),
            t("toolbar.filter_ads"),
            t("toolbar.filter_custom"),
            t("toolbar.filter_system"),
        ])
        self.btn_browse.setText(t("toolbar.browse"))
        self.btn_download.setText(t("toolbar.download"))
        self.btn_workspace.setText(t("toolbar.workspace"))
        self.btn_reload.setText(t("toolbar.reload"))
        self.btn_toolbox.setText(t("toolbar.toolbox"))
        self.btn_clear_log.setText(t("log_panel.clear"))
        self.btn_collapse_log.setToolTip(t("log_panel.expand_tooltip"))
        self.mode_combo.setToolTip(t("ui_mode.tooltip"))
        self._populate_mode_combo()
        self.toolbox.retranslate()
        if hasattr(self, "settings_page"):
            self.settings_page.retranslate()
        if hasattr(self, "switches_panel"):
            self.switches_panel.retranslate()
        for widget, key, icon in self._tools_items:
            text = t(key)
            widget.setText(f"{icon}  {text}" if icon else text)
        self.status_bar.showMessage(t("status.ready"))
        # Rebuild app list to refresh localized text
        self.controller.load_device_apps()
        self._update_apps_empty_state()
        # Re-render the open detail page with the new language (findings are
        # localized at display time from the raw English analysis).
        self.controller.reemit_analysis()

    # ------------------------------------------------------------
    def _populate_mode_combo(self) -> None:
        """Fill the mode selector, preserving the current selection."""
        from core.ui_mode import UIMode, get_ui_mode

        self.mode_combo.blockSignals(True)
        self.mode_combo.clear()
        self.mode_combo.addItems([m.label for m in UIMode])
        try:
            self.mode_combo.setCurrentIndex(
                list(UIMode).index(get_ui_mode())
            )
        except ValueError:
            self.mode_combo.setCurrentIndex(1)
        self.mode_combo.blockSignals(False)

    def _on_ui_mode_changed(self, index: int) -> None:
        from core.ui_mode import UIMode, set_ui_mode

        modes = list(UIMode)
        if 0 <= index < len(modes):
            mode = set_ui_mode(modes[index])
            self._on_log(f"[i] UI mode: {mode.label}")
            self.status_bar.showMessage(t(f"ui_mode.{mode.value}_hint"))

    def _on_workspace_clicked(self) -> None:
        self.controller.open_workspace()

    def _on_reload_clicked(self) -> None:
        self.app_list.clear_all()
        self.controller.load_device_apps()
        self._update_apps_empty_state()
        self._refresh_device_gate()

    def _refresh_device_gate(self) -> None:
        """Re-evaluate ADB device presence and gate the switches panel (Issue #7)."""
        connected = SwitchesPanel._detect_device()
        self.switches_panel.set_device_connected(connected)
        if connected:
            self._on_log(t("main_window.device_connected"))
        else:
            self._on_log(t("main_window.device_disconnected"))

    def _on_toolbox_clicked(self) -> None:
        btn = self.btn_toolbox
        pos = btn.mapToGlobal(btn.rect().bottomLeft())
        self.toolbox.exec(pos)

    def _on_escape(self) -> None:
        if self.stacked.currentIndex() != 0:
            self._set_page(0)

    def _on_app_context_menu(
        self, pkg: str, name: str,
        colors: list[str], findings: list[dict],
    ) -> None:
        self.controller.open_menu_of_patches(pkg, name, colors, findings)

    def _on_app_action(self, action: str, pkg: str, name: str) -> None:
        if action == "backup":
            self.controller.backup_app(pkg, name)
        elif action == "reinstall":
            self.controller.reinstall_app(pkg, name)

    def _on_app_double_click(self, item) -> None:
        self.controller.on_app_double_click(item)

    def _on_detail_action(self, action: str) -> None:
        self.controller.handle_detail_action(action)

    def _on_rebuild_clicked(self) -> None:
        self.controller.open_rebuild_dialog()

    def _on_menu_of_patches_clicked(self) -> None:
        self.controller.open_menu_of_patches(
            self.controller.last_package,
            self.controller.last_app_name,
            self.controller.last_colors,
            self.controller.last_findings,
            use_tree=True,
        )

    def _on_iap_manager(self) -> None:
        from .iap_manager_dialog import IAPManagerDialog
        dlg = IAPManagerDialog(
            self.controller.iap_manager, self.window()
        )
        dlg.exec()

    def _on_download_patch(self) -> None:
        # "Download Custom Patches" → discover patches compatible with the
        # loaded APK (LP-parity), with a manual-URL fallback in the dialog.
        self.controller.open_compatible_patches()

    def _on_compatible_patches(self, matches: list) -> None:
        from .compatible_patches_dialog import CompatiblePatchesDialog

        if not matches:
            self._on_log(t("compatible_patches.none_log"))
        else:
            self._on_log(
                t("compatible_patches.found", count=len(matches))
            )
        dlg = CompatiblePatchesDialog(
            self.controller.last_app_name,
            self.controller.last_package,
            matches,
            self,
        )
        dlg.patch_chosen.connect(
            self.controller.download_and_apply_patch
        )
        dlg.manual_requested.connect(self._on_download_patch_url)
        dlg.exec()

    def _on_system_tool(self, tool_name: str) -> None:
        # Non-ADB toolbox actions handled directly.
        if tool_name == "import_lpzip":
            self._on_import_lpzip()
            return
        if tool_name == "bootlist":
            self._on_bootlist_manager()
            return
        if tool_name == "lpzip_builder":
            self._on_lpzip_builder()
            return
        if tool_name == "export_settings":
            self._on_export_settings()
            return
        if tool_name == "import_settings":
            self._on_import_settings()
            return
        if tool_name == "download_patch_url":
            self._on_download_patch_url()
            return
        if tool_name == "search_community":
            self._on_search_community()
            return

        # Real ADB-backed execution with honest degradation (replaces the old
        # log-only stub). Never fakes success.
        from core.system_tools import execute as run_system_tool

        self._on_log(f"[i] [Toolbox] Running tool: {tool_name}")
        result = run_system_tool(tool_name)
        if result.success:
            self._on_log(f"[+] [Toolbox] {tool_name}: {result.message}")
            self.status_bar.showMessage(
                t("toolbox_menu.tool_ok", tool=tool_name)
            )
        else:
            self._on_log(f"[!] [Toolbox] {tool_name}: {result.message}")
            QMessageBox.warning(
                self,
                t("toolbox_menu.tool_failed_title"),
                t("toolbox_menu.tool_failed", tool=tool_name, reason=result.message),
            )

    def _on_import_lpzip(self) -> None:
        from PyQt6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getOpenFileName(
            self,
            t("toolbox_menu.import_lpzip"),
            "",
            t("main_window.patch_file_filter"),
        )
        if path:
            self._on_log(t("main_window.lpzip_selected_log", path=path))
            self.controller.load_apk(path)

    def _on_bootlist_manager(self) -> None:
        from core.bootlist import get_bootlist

        entries = get_bootlist(log_callback=self._on_log).get_entries()
        if not entries:
            QMessageBox.information(
                self,
                t("toolbox_menu.bootlist_manager"),
                t("toolbox_menu.bootlist_empty"),
            )
            return
        lines = [
            f"• {e.get('package', '?')}  [{', '.join(e.get('modes', []))}]"
            for e in entries
        ]
        QMessageBox.information(
            self,
            t("toolbox_menu.bootlist_manager"),
            t("toolbox_menu.bootlist_count", count=len(entries))
            + "\n"
            + "\n".join(lines),
        )

    def _on_lpzip_builder(self) -> None:
        from ui.lpzip_builder_dialog import LpzipBuilderDialog

        dlg = LpzipBuilderDialog(self)
        if dlg.exec():
            path = getattr(dlg, "saved_path", "")
            if path:
                self._on_log(
                    t("main_window.lpzip_saved_log", path=path)
                )
                self.status_bar.showMessage(
                    t("main_window.lpzip_saved_status")
                )

    def _on_export_settings(self) -> None:
        from PyQt6.QtWidgets import QFileDialog

        from core.settings_io import export_settings

        path, _ = QFileDialog.getSaveFileName(
            self,
            t("toolbox_menu.export_settings"),
            "lp_pc_config.yaml",
            t("main_window.settings_file_filter"),
        )
        if not path:
            return
        ok, msg = export_settings(path)
        if ok:
            self._on_log(t("main_window.settings_exported_log", path=msg))
            self.status_bar.showMessage(t("main_window.settings_exported_status"))
        else:
            QMessageBox.warning(
                self,
                t("toolbox_menu.settings_io_failed_title"),
                t("main_window.settings_export_failed", reason=msg),
            )

    def _on_import_settings(self) -> None:
        from PyQt6.QtWidgets import QFileDialog

        from core.settings_io import import_settings

        path, _ = QFileDialog.getOpenFileName(
            self,
            t("toolbox_menu.import_settings"),
            "",
            t("main_window.settings_file_filter"),
        )
        if not path:
            return
        ok, msg, warnings = import_settings(path)
        if not ok:
            QMessageBox.warning(
                self,
                t("toolbox_menu.settings_io_failed_title"),
                t("main_window.settings_import_failed", reason=msg),
            )
            return
        self._on_log(t("main_window.settings_imported_log", path=msg))
        if warnings:
            preview = "\n".join(f"• {w}" for w in warnings[:10])
            QMessageBox.warning(
                self,
                t("toolbox_menu.settings_io_warn_title"),
                t("main_window.settings_import_warnings", count=len(warnings))
                + "\n"
                + preview,
            )
        else:
            self.status_bar.showMessage(
                t("main_window.settings_imported_status")
            )

    def _on_start_mcp(self) -> None:
        import subprocess
        import sys
        from pathlib import Path

        if self._mcp_is_running():
            self._on_log(t("mcp.server_started"))
            if hasattr(self, "settings_page"):
                self.settings_page.set_mcp_running(True)
            return

        # main_window.py -> ui/ -> src/ -> <repo root>. ``python -m src.mcp``
        # needs the *repo root* on sys.path (that is where the ``src`` package
        # lives); using ``.../src`` as cwd made the module unresolvable
        # ("No module named 'src'") so the server never started.
        #
        # Launch the streamable-HTTP transport so remote MCP clients (e.g. an
        # OpenCode ``{"type":"remote","url":"http://127.0.0.1:8765/mcp"}``
        # entry) can actually connect. The stdio transport has no TCP listener,
        # which is why the remote URL used to fail with ECONNREFUSED.
        project_root = Path(__file__).resolve().parent.parent.parent
        from mcp.http_server import DEFAULT_HOST, DEFAULT_PATH, DEFAULT_PORT

        self._mcp_url = f"http://{DEFAULT_HOST}:{DEFAULT_PORT}{DEFAULT_PATH}"

        # If something is already listening on the port (e.g. a server started
        # by a previous run of the app), spawning another would crash with
        # "address already in use" and the client would keep talking to the old
        # one. Detect that and reuse it instead.
        import socket

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.3)
            in_use = s.connect_ex((DEFAULT_HOST, DEFAULT_PORT)) == 0
        if in_use:
            # Reuse an externally-running server: record it as "running" via a
            # sentinel so Stop clears the handle (no dead-handle loop).
            self._mcp_proc = _ExternalMCPProc()
            self._on_log(t("main_window.mcp_already_running", url=self._mcp_url))
            self.status_bar.showMessage(t("main_window.mcp_already_running", url=self._mcp_url))
            if hasattr(self, "settings_page"):
                self.settings_page.set_mcp_running(True)
            return

        cmd = [sys.executable, "-m", "src.mcp", "--http",
               "--host", DEFAULT_HOST, "--port", str(DEFAULT_PORT),
               "--path", DEFAULT_PATH]
        try:
            creation = 0
            if sys.platform == "win32":
                # Run the server with NO console window: a new console would
                # pop up and surface the server's own "Starting MCP server…"
                # log line. CREATE_NO_WINDOW keeps it silent in the background.
                creation = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self._mcp_proc = subprocess.Popen(
                cmd, cwd=str(project_root), creationflags=creation
            )
        except Exception as e:
            self._mcp_proc = None
            self._on_log(t("main_window.mcp_failed", reason=str(e)))
            QMessageBox.warning(
                self,
                t("main_window.mcp_start"),
                t("main_window.mcp_failed", reason=str(e)),
            )
            return
        self._on_log(t("main_window.mcp_started"))
        self._on_log(self._mcp_url)
        self.status_bar.showMessage(t("main_window.mcp_started"))
        if hasattr(self, "settings_page"):
            self.settings_page.set_mcp_running(True)

    def _on_download_patch_url(self) -> None:
        from PyQt6.QtWidgets import QInputDialog

        from patcher.custom_patch_downloader import CustomPatchDownloader

        url, ok = QInputDialog.getText(
            self,
            t("toolbox_menu.download_patch_url"),
            t("main_window.patch_url_prompt"),
        )
        url = url.strip()
        if not ok or not url:
            return
        self._on_log(t("main_window.patch_url_downloading", url=url))
        downloader = CustomPatchDownloader(log_callback=self._on_log)
        path = downloader.download_from_url(url)
        if not path:
            QMessageBox.warning(
                self,
                t("toolbox_menu.download_patch_url"),
                t("main_window.patch_url_failed", url=url),
            )
            return
        self._on_log(t("main_window.patch_url_downloaded", path=path))
        self.controller.load_apk(path)

    def _on_search_community(self) -> None:
        from PyQt6.QtWidgets import QInputDialog

        from patcher.custom_patch_downloader import CustomPatchDownloader

        query, ok = QInputDialog.getText(
            self,
            t("toolbox_menu.search_community"),
            t("main_window.community_search_prompt"),
        )
        query = query.strip()
        if not ok or not query:
            return
        self._on_log(t("main_window.community_searching", query=query))
        downloader = CustomPatchDownloader(log_callback=self._on_log)
        results = downloader.search_patches(query)
        if not results:
            QMessageBox.information(
                self,
                t("toolbox_menu.search_community"),
                t("main_window.community_no_results", query=query),
            )
            return
        self._on_log(
            t("main_window.community_results", count=len(results))
        )
        for r in results[:20]:
            self._on_log(
                f"    • {r.get('name', '?')} {r.get('version', '')} "
                f"— {r.get('url', '')}"
            )
        # Download the top match and import it through the normal patch path.
        top = results[0]
        self._on_log(
            t("main_window.community_downloading", name=top.get("name", query))
        )
        path = downloader.download_patch(top["url"])
        if not path:
            QMessageBox.warning(
                self,
                t("toolbox_menu.search_community"),
                t("main_window.community_download_failed",
                  name=top.get("name", query)),
            )
            return
        self._on_log(t("main_window.community_downloaded", path=path))
        self.controller.load_apk(path)

    def _on_system_patch(
        self, action: str, features: dict
    ) -> None:
        if action == "system_patch":
            enabled = [k for k, v in features.items() if v]
            self._on_log(
                f"[*] [Toolbox] System patch: {', '.join(enabled)}"
            )
            QMessageBox.information(
                self, t("main_window.system_patch_title"),
                t("main_window.system_patch_msg"),
            )
        elif action == "test_patch":
            self._on_log(t("main_window.test_patch_log"))

    def _filter_apps(self) -> None:
        text = self.search_edit.text().lower()
        filt = self.filter_combo.currentText()
        self.app_list.filter(text, filt)

    # ============================================================
    # CONTROLLER → UI
    # ============================================================
    def _on_log(self, message: str) -> None:
        self.log.append_log(message)

    def _on_status(self, message: str) -> None:
        self.status_bar.showMessage(message)

    def _on_analysis_ready(self, result: dict) -> None:
        self.apk_detail.populate(result)

    def _on_recommendations_ready(self, plan) -> None:
        # Advisory recommendation panel + proactive status-bar notification.
        self.apk_detail.set_recommendations(plan)
        if plan is not None and plan.has_strong:
            strongest = plan.strongest
            label = ""
            if strongest is not None:
                label = t(strongest.title_key)
            self.status_bar.showMessage(
                t("notifications.strong_recommendation", patch=label)
            )

    def _on_show_recommendations(self, plan) -> None:
        from .recommendation_dialog import RecommendationDialog

        dlg = RecommendationDialog(plan, self)
        dlg.select_requested.connect(
            self.controller.open_recommended_patches
        )
        dlg.exec()

    def _on_progress(self, current: int, total: int) -> None:
        if total > 0:
            pct = int(current * 100 / total)
            self.progress_container.setVisible(True)
            self.progress_bar.setValue(pct)

    def _on_step_update(self, step_name: str, pct: int) -> None:
        self.progress_container.setVisible(True)
        self.step_label.setText(f"⏳ {step_name}")
        self.progress_bar.setValue(max(0, min(100, pct)))

    def _hide_progress(self) -> None:
        self.progress_container.setVisible(False)
        self.step_label.setText("")
        self.progress_bar.setValue(0)

    def _show_detail_page(self) -> None:
        self._set_page(1)

    # ============================================================
    # SAFETY PROMPT
    # ============================================================
    def _on_safety_prompt(
        self, reason: str, details: dict, count: int, callback
    ) -> None:
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Icon.Warning)
        msg.setWindowTitle(t("dialog.common.warning_title"))
        msg.setTextFormat(Qt.TextFormat.RichText)

        msg.setText(
            t("main_window.safety_detected", reason=reason.upper(), count=count)
        )

        detail_lines = [
            f"&nbsp;&nbsp;• <b>{k}</b>: {v}"
            for k, v in details.items()
        ]
        msg.setInformativeText(
            t("main_window.safety_details")
            + "<br>"
            + "<br>".join(detail_lines)
            + "<br><br>"
            f"<b>{t('dialog.common.continue')}</b>: "
            f"{t('main_window.safety_continue')}<br>"
            f"<b>{t('dialog.common.stop')}</b>: "
            f"{t('main_window.safety_stop')}"
        )

        msg.setStandardButtons(
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No
        )
        yes_btn = msg.button(QMessageBox.StandardButton.Yes)
        if yes_btn is not None:
            yes_btn.setText(t("dialog.common.continue"))
        no_btn = msg.button(QMessageBox.StandardButton.No)
        if no_btn is not None:
            no_btn.setText(t("dialog.common.stop"))
        msg.setDefaultButton(QMessageBox.StandardButton.No)
        msg.setWindowModality(Qt.WindowModality.ApplicationModal)

        user_continue = msg.exec() == QMessageBox.StandardButton.Yes

        self.log.append_log(
            t(
                "main_window.safety_choice_log",
                user_choice="CONTINUE" if user_continue else "STOP",
            )
        )

        with contextlib.suppress(Exception):
            callback(user_continue)

    # ============================================================
    # LOG PANEL — collapse toggle
    # ============================================================
    def _toggle_collapse_log(self) -> None:
        """Collapse/expand log bằng cách set splitter sizes."""
        if not hasattr(self, "main_splitter"):
            return

        sizes = self.main_splitter.sizes()
        if sizes[1] <= 60:
            # Expand
            total = sum(sizes)
            self.main_splitter.setSizes([int(total * 0.75), int(total * 0.25)])
            self.btn_collapse_log.setText("⤓")
        else:
            # Collapse
            total = sum(sizes)
            self.main_splitter.setSizes([total - 40, 40])
            self.btn_collapse_log.setText("⤒")

    def _clear_log(self) -> None:
        self.log.clear_log()

    # ============================================================
    # DRAG & DROP
    # ============================================================
    _DROP_EXTS = (".apk", ".xapk", ".apks")

    def _is_valid_drop(self, mime) -> bool:
        if not mime.hasUrls():
            return False
        for url in mime.urls():
            p = url.toLocalFile().lower()
            if p.endswith(self._DROP_EXTS):
                return True
        return False

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self._is_valid_drop(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if self._is_valid_drop(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        for url in event.mimeData().urls():
            p = url.toLocalFile()
            if p.lower().endswith(self._DROP_EXTS):
                self._on_log(f"[*] Drop file: {p}")
                self.controller.load_apk(p)
                event.acceptProposedAction()
                return
        event.ignore()

    # ============================================================
    # CLOSE
    # ============================================================
    def closeEvent(self, event) -> None:  # noqa: N802
        self._on_log(t("main_window.closing_log"))
        event.accept()
