"""
Rebuild dialog — choose multiple patches with individual configuration.
"""
from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.i18n import t

from .patch_config_dialog import PatchConfigDialog
from .preview_dialog import PreviewDialog


class RebuildDialog(QDialog):
    rebuild_requested = pyqtSignal(str)

    PATCHES: list[dict] = [
        {
            "name": "license",
            "label": "rebuild_dialog.patch.license",
            "configurable": True,
            "default_mode": "auto",
            "options": {
                "auto": "rebuild_dialog.opt.license.auto",
                "dex": "rebuild_dialog.opt.license.dex",
                "extreme": "rebuild_dialog.opt.license.extreme",
                "reverse": "rebuild_dialog.opt.license.reverse",
            },
        },
        {
            "name": "ads",
            "label": "rebuild_dialog.patch.ads",
            "configurable": True,
            "default_mode": "remove",
            "options": {
                "remove": "rebuild_dialog.opt.ads.remove",
                "offline": "rebuild_dialog.opt.ads.offline",
                "links": "rebuild_dialog.opt.ads.links",
                "full_offline": "rebuild_dialog.opt.ads.full_offline",
            },
        },
        {
            "name": "iap",
            "label": "rebuild_dialog.patch.iap",
            "configurable": True,
            "default_mode": "dex",
            "options": {
                "dex": "rebuild_dialog.opt.iap.dex",
                "proxy": "rebuild_dialog.opt.iap.proxy",
                "aidl": "rebuild_dialog.opt.iap.aidl",
            },
        },
        {
            "name": "change_perms",
            "label": "rebuild_dialog.patch.change_perms",
            "configurable": False,
            "default_mode": None,
            "options": {},
        },
        {
            "name": "custom",
            "label": "rebuild_dialog.patch.custom",
            "configurable": False,
            "default_mode": None,
            "options": {},
        },
        {
            "name": "resign",
            "label": "rebuild_dialog.patch.resign",
            "configurable": False,
            "default_mode": None,
            "options": {},
        },
    ]

    EXTRA_OPTIONS = [
        ("save_purchase", "rebuild_dialog.extra.save_purchase"),
        ("auto_repeat", "rebuild_dialog.extra.auto_repeat"),
        ("sig_disable", "rebuild_dialog.extra.sig_disable"),
        ("sig_integrity", "rebuild_dialog.extra.sig_integrity"),
        ("sig_fake_archive", "rebuild_dialog.extra.sig_fake_archive"),
        ("sig_killer", "rebuild_dialog.extra.sig_killer"),
    ]

    def __init__(self, app_name: str, package: str = "", parent=None):
        super().__init__(parent)
        self.app_name = app_name
        self.package = package
        self.patch_widgets: dict[str, dict] = {}
        self.extra_widgets: dict[str, QCheckBox] = {}

        self.setWindowTitle(
            t("rebuild_dialog.title", name=app_name)
        )
        # Reasonable size, not infinitely stretchable
        self.resize(640, 700)
        self.setMinimumSize(560, 500)
        self.setMaximumHeight(900)

        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(16, 16, 16, 16)

        title = QLabel(
            f"<b style='font-size:13px;'>"
            f"{t('rebuild_dialog.header', name=self.app_name)}</b>"
        )
        layout.addWidget(title)

        # Scroll area — takes most space, but does not stretch the dialog
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )

        content = QWidget()
        self.scroll_layout = QVBoxLayout(content)
        self.scroll_layout.setSpacing(6)
        self.scroll_layout.setContentsMargins(4, 4, 4, 4)

        for patch in self.PATCHES:
            self.scroll_layout.addWidget(self._create_patch_row(patch))

        self.scroll_layout.addSpacing(8)
        self.scroll_layout.addWidget(
            QLabel(t("rebuild_dialog.extra_header"))
        )
        for key, label_key in self.EXTRA_OPTIONS:
            chk = QCheckBox(t(label_key))
            self.scroll_layout.addWidget(chk)
            self.extra_widgets[key] = chk

        # Advanced
        adv_group = QGroupBox(t("rebuild_dialog.advanced"))
        adv_layout = QVBoxLayout(adv_group)

        key_row = QHBoxLayout()
        key_row.addWidget(QLabel(t("rebuild_dialog.key_type")))
        self.key_combo = QComboBox()
        self.key_combo.addItems(
            ["testkey", "platform", "media", "shared"]
        )
        key_row.addWidget(self.key_combo)
        adv_layout.addLayout(key_row)

        pkg_row = QHBoxLayout()
        pkg_row.addWidget(QLabel(t("rebuild_dialog.forced_pkg")))
        self.pkg_spin = QSpinBox()
        self.pkg_spin.setRange(1, 127)
        self.pkg_spin.setValue(127)
        pkg_row.addWidget(self.pkg_spin)
        adv_layout.addLayout(pkg_row)

        self.scroll_layout.addWidget(adv_group)
        self.scroll_layout.addStretch()

        scroll.setWidget(content)
        layout.addWidget(scroll, 1)

        # Bottom buttons — always at the bottom, not stretched
        btns = QHBoxLayout()
        preview = QPushButton(t("rebuild_dialog.btn_preview"))
        preview.clicked.connect(self._show_preview)
        btns.addWidget(preview)

        btns.addStretch()

        build = QPushButton(t("rebuild_dialog.btn_build"))
        build.setStyleSheet(
            "background-color:#238636; color:white; "
            "font-weight:bold; padding:8px 20px; border-radius:6px;"
        )
        build.clicked.connect(self._on_build)
        btns.addWidget(build)

        cancel = QPushButton(t("dialog.common.cancel"))
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        layout.addLayout(btns)

    def _create_patch_row(self, patch: dict) -> QFrame:
        row = QFrame()
        row.setFrameShape(QFrame.Shape.StyledPanel)
        row.setStyleSheet(
            "QFrame { padding:4px; background:#161b22; "
            "border:1px solid #30363d; border-radius:6px; }"
        )
        rl = QHBoxLayout(row)
        rl.setContentsMargins(8, 6, 8, 6)

        chk = QCheckBox()
        rl.addWidget(chk)

        label = QLabel(t(patch["label"]))
        label.setFont(QFont("Segoe UI", 10))
        rl.addWidget(label, 1)

        if patch["configurable"]:
            btn = QPushButton("⚙️")
            btn.setFixedSize(30, 30)
            btn.setToolTip(t("rebuild_dialog.config_tip"))
            btn.clicked.connect(
                lambda _=None, p=patch: self._open_config(p)
            )
            rl.addWidget(btn)

        self.patch_widgets[patch["name"]] = {
            "checkbox": chk,
            "mode": patch["default_mode"],
        }
        return row

    def _open_config(self, patch: dict) -> None:
        current = self.patch_widgets[patch["name"]]["mode"]
        options = {
            key: t(key_val) for key, key_val in patch["options"].items()
        }
        dlg = PatchConfigDialog(
            t(patch["label"]), options, current, self
        )
        if dlg.exec():
            self.patch_widgets[patch["name"]]["mode"] = dlg.get_mode()

    def _collect_selection(self) -> list[str]:
        selected: list[str] = []
        for patch in self.PATCHES:
            name = patch["name"]
            w = self.patch_widgets[name]
            if not w["checkbox"].isChecked():
                continue
            mode = w["mode"]
            if mode:
                selected.append(f"{name}:{mode}")
            else:
                selected.append(name)
        for key, chk in self.extra_widgets.items():
            if chk.isChecked():
                selected.append(key)
        return selected

    def _show_preview(self) -> None:
        selected = self._collect_selection()
        if not selected:
            QMessageBox.warning(
                self, t("rebuild_dialog.no_selection_title"),
                t("rebuild_dialog.no_selection_msg"),
            )
            return
        items = []
        for s in selected:
            if ":" in s:
                name, mode = s.split(":", 1)
                items.append({"label": name, "mode": mode})
            else:
                items.append({"label": s})
        dlg = PreviewDialog(items, self)
        if dlg.exec():
            self._on_build()

    def _on_build(self) -> None:
        selected = self._collect_selection()
        if not selected:
            QMessageBox.warning(
                self, t("rebuild_dialog.no_selection_title"),
                t("rebuild_dialog.no_selection_msg"),
            )
            return
        mode_string = ",".join(selected)
        self.rebuild_requested.emit(mode_string)
        self.accept()

    def get_key_type(self) -> str:
        return self.key_combo.currentText()

    def get_forced_package_id(self) -> int | None:
        v = self.pkg_spin.value()
        return None if v == 127 else v
