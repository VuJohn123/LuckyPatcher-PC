"""
Toolbox menu — patch hệ thống + công cụ bổ trợ.

v2 (2026):
  - Wire to controller cho các action cần backend.
  - Menu signal handlers có try/except.
"""
from __future__ import annotations

from typing import cast

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QMenu, QMessageBox

from core.i18n import t


class ToolboxMenu(QMenu):
    patch_requested = pyqtSignal(str, dict)
    clone_requested = pyqtSignal()
    iap_manager_requested = pyqtSignal()
    download_patch_requested = pyqtSignal()
    system_tool_requested = pyqtSignal(str)
    check_updates_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(t("toolbox_menu.title"), parent)
        self._i18n_items: list[tuple[QAction | QMenu, str]] = [
            (self, "toolbox_menu.title"),
        ]
        self._build()

    def _track(self, item: QAction | QMenu, key: str) -> None:
        self._i18n_items.append((item, key))

    def _action(
        self,
        menu: QMenu,
        key: str,
        slot=None,
        *,
        checkable: bool = False,
    ) -> QAction:
        if slot is None:
            action = menu.addAction(t(key))
        else:
            action = menu.addAction(t(key), slot)
        if checkable:
            action.setCheckable(True)
        self._track(action, key)
        return action

    def _submenu(self, parent: QMenu, key: str) -> QMenu:
        sub = cast(QMenu, parent.addMenu(t(key)))
        self._track(sub, key)
        return sub

    def _build(self) -> None:
        # Patch to Android
        android = self._submenu(self, "toolbox_menu.patch_to_android")
        self.act_sig_true = self._action(
            android,
            "toolbox_menu.sig_always_true",
            checkable=True,
        )
        self.act_disable_apk_sig = self._action(
            android,
            "toolbox_menu.disable_apk_sig",
            checkable=True,
        )
        self.act_disable_zip_sig = self._action(
            android,
            "toolbox_menu.disable_zip_sig",
            checkable=True,
        )

        android.addSeparator()
        self._action(
            android,
            "toolbox_menu.apply_selected",
            self._apply_system_patches,
        )
        self._action(
            android,
            "toolbox_menu.run_test",
            self._run_test,
        )

        self.addSeparator()

        self._action(
            self,
            "toolbox_menu.install_modded_playstore",
            self._install_modded_playstore,
        )
        self._action(
            self,
            "toolbox_menu.force_root_check",
            self._force_root_check,
        )

        # Xposed
        xposed = self._submenu(self, "toolbox_menu.xposed_settings")
        self._action(
            xposed,
            "toolbox_menu.xposed_iap",
            lambda: self.system_tool_requested.emit("xposed_iap"),
        )
        self._action(
            xposed,
            "toolbox_menu.xposed_enable",
            lambda: self.system_tool_requested.emit("xposed_enable"),
        )

        self.addSeparator()

        # Batch
        batch = self._submenu(self, "toolbox_menu.batch_operations")
        self._action(
            batch,
            "toolbox_menu.backup_selected",
            lambda: self.system_tool_requested.emit("backup"),
        )
        self._action(
            batch,
            "toolbox_menu.remove_iap",
            self._open_iap_manager,
        )

        # Tools
        tools = self._submenu(self, "toolbox_menu.tools")
        self._action(
            tools,
            "toolbox_menu.install_supersu",
            lambda: self.system_tool_requested.emit("install_supersu"),
        )
        self._action(
            tools,
            "toolbox_menu.install_busybox",
            lambda: self.system_tool_requested.emit("install_busybox"),
        )
        self._action(
            tools,
            "toolbox_menu.clear_dalvik",
            lambda: self.system_tool_requested.emit("clear_dalvik"),
        )
        self._action(
            tools,
            "toolbox_menu.move_to_system",
            lambda: self.system_tool_requested.emit("move_system"),
        )

        self.addSeparator()

        self._action(
            self,
            "toolbox_menu.clone_app",
            self._clone_app,
        )

        self.addSeparator()

        self._action(
            self,
            "toolbox_menu.disable_billing",
            lambda: self.system_tool_requested.emit("disable_billing"),
        )
        self._action(
            self,
            "toolbox_menu.change_directory",
            lambda: self.system_tool_requested.emit("change_dir"),
        )
        self._action(
            self,
            "toolbox_menu.download_patches",
            self._download_patch,
        )

        self.addSeparator()

        self._action(
            self,
            "toolbox_menu.import_lpzip",
            lambda: self.system_tool_requested.emit("import_lpzip"),
        )
        self._action(
            self,
            "toolbox_menu.bootlist_manager",
            lambda: self.system_tool_requested.emit("bootlist"),
        )
        self._action(
            self,
            "toolbox_menu.lpzip_builder",
            lambda: self.system_tool_requested.emit("lpzip_builder"),
        )
        self._action(
            self,
            "toolbox_menu.export_settings",
            lambda: self.system_tool_requested.emit("export_settings"),
        )
        self._action(
            self,
            "toolbox_menu.import_settings",
            lambda: self.system_tool_requested.emit("import_settings"),
        )
        self._action(
            self,
            "toolbox_menu.download_patch_url",
            lambda: self.system_tool_requested.emit("download_patch_url"),
        )
        self._action(
            self,
            "toolbox_menu.search_community",
            lambda: self.system_tool_requested.emit("search_community"),
        )
        self._action(
            self,
            "toolbox_menu.check_updates",
            self.check_updates_requested.emit,
        )

    def retranslate(self) -> None:
        for item, key in self._i18n_items:
            text = t(key)
            if isinstance(item, QMenu):
                item.setTitle(text)
            else:
                item.setText(text)

    # ============================================================
    # Handlers
    # ============================================================
    def _apply_system_patches(self) -> None:
        features = {}
        if self.act_sig_true.isChecked():
            features["signature_verification_always_true"] = True
        if self.act_disable_apk_sig.isChecked():
            features["disable_apk_signature_verification"] = True
        if self.act_disable_zip_sig.isChecked():
            features["disable_zip_signature_verification"] = True
        if not features:
            QMessageBox.information(
                self, t("dialog.common.ok"), t("toolbox_menu.no_patch_selected")
            )
            return
        self.patch_requested.emit("system_patch", features)

    def _run_test(self) -> None:
        self.patch_requested.emit("test_patch", {})

    def _install_modded_playstore(self) -> None:
        QMessageBox.information(
            self, t("toolbox_menu.modded_playstore_title"),
            t("toolbox_menu.modded_playstore_msg"),
        )

    def _force_root_check(self) -> None:
        try:
            from core.device_bridge import check_root
            ok = check_root()
        except Exception:
            ok = False
        if ok:
            QMessageBox.information(
                self, t("toolbox_menu.root_title"),
                t("toolbox_menu.root_ok")
            )
        else:
            QMessageBox.warning(
                self, t("toolbox_menu.root_title"),
                t("toolbox_menu.root_missing")
            )

    def _open_iap_manager(self) -> None:
        self.iap_manager_requested.emit()

    def _clone_app(self) -> None:
        # Emit signal — controller sẽ mở CloneDialog (cần biết APK hiện tại)
        self.clone_requested.emit()

    def _download_patch(self) -> None:
        self.download_patch_requested.emit()
