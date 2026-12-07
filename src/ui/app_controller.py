"""
AppController — tách logic business khỏi MainWindow.

v4 (2026):
  - Intercept RebuildTreeDialog submissions → route qua _on_rebuild_submit.
  - Special modes (change_perms/resign/clone) mở dialog trước pipeline.
  - Log chi tiết permission sẽ xóa.
  - Cleanup env vars sau pipeline.
  - Debug logs để trace flow.
"""
from __future__ import annotations

import logging
import os
import sys
import threading
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import QDialog, QFileDialog, QMessageBox

from core.i18n import get_language, set_language, t
from core.pipeline_signals import PipelineSignals
from patcher.iap_manager import IAPManager
from scanner.installed_apps import get_installed_apps

logger = logging.getLogger(__name__)

# Modes cần dialog riêng trước khi chạy pipeline
_SPECIAL_MODES = frozenset({
    "change_perms", "resign", "clone",
})


class AppController(QObject):
    """Controller chính — delegate signals cho MainWindow."""

    # ---- Public signals ----
    analysis_ready = pyqtSignal(dict)
    log_message = pyqtSignal(str)
    status_message = pyqtSignal(str)
    progress_update = pyqtSignal(int, int)
    progress_hide = pyqtSignal()
    show_detail_page = pyqtSignal()
    step_update = pyqtSignal(str, int)
    safety_prompt_requested = pyqtSignal(str, dict, int, object)
    _suggest_signal = pyqtSignal(list)
    recommendations_ready = pyqtSignal(object)  # core.patch_recommender.Plan
    compatible_patches_ready = pyqtSignal(list)
    download_ready = pyqtSignal(str)
    download_error = pyqtSignal(str)
    # Worker → UI thread: device apps (ADB list) fetched off the UI thread so
    # the 15s `adb shell pm list packages` call never blocks startup.
    device_apps_ready = pyqtSignal(list)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.apk_path: str | None = None
        self.iap_manager = IAPManager()
        self.last_findings: list[dict] = []
        self.last_colors: list[str] = ["white"]
        self.last_package: str = ""
        self.last_app_name: str = ""
        self._last_summary: dict = {}
        # Icon handling: a download worker stashes the freshly-fetched icon in
        # ``_pending_icon_path``; ``load_apk`` promotes it to
        # ``_current_icon_path`` so the analyzer summary can surface it.
        self._pending_icon_path: str | None = None
        self._current_icon_path: str | None = None
        self.last_plan = None  # core.patch_recommender.Plan | None

        self._suggest_signal.connect(
            self._handle_suggestions_on_main
        )
        self.download_ready.connect(self._on_download_ready)
        self.download_error.connect(self._on_download_error)
        self.device_apps_ready.connect(self._apply_device_apps)

    def get_language(self) -> str:
        """Get current language."""
        return get_language()

    def set_language(self, lang: str) -> None:
        """Set current language."""
        set_language(lang)

    # ============================================================
    # APK LOADING
    # ============================================================
    def browse_apk(self) -> None:
        file, _ = QFileDialog.getOpenFileName(
            self.window,
            t("app_controller.browse_dialog_title"),
            "",
            "Android packages (*.apk *.xapk *.apks);;"
            "APK (*.apk);;XAPK (*.xapk);;APKS (*.apks);;"
            "All files (*.*)",
        )
        if file:
            self.load_apk(file)

    def load_apk(self, file: str) -> None:
        file_lower = file.lower()

        if file_lower.endswith((".apks", ".xapk")):
            self.log_message.emit(
                t("app_controller.detected_bundle", name=Path(file).name)
            )
            self.log_message.emit(t("app_controller.converting_bundle"))
            try:
                file = self._convert_bundle(file)
                self.log_message.emit(t("app_controller.converted", path=file))
            except Exception as e:
                QMessageBox.critical(
                    self.window, t("app_controller.convert_failed_title"),
                    t("app_controller.convert_failed_msg", error=e),
                )
                return

        self.apk_path = file
        self.status_message.emit(t("app_controller.loaded", name=Path(file).name))
        self.log_message.emit(t("app_controller.selected", path=file))

        # Promote any icon fetched during a download into the active summary.
        self._current_icon_path = self._pending_icon_path
        self._pending_icon_path = None

        try:
            size = Path(file).stat().st_size
        except Exception:
            size = 0

        basic_info = {
            "findings": [],
            "summary": {
                "app_name": Path(file).stem,
                "package": t("app_controller.analyzing"),
                "version": "",
                "apk_path": file,
                "size": size,
                "icon_path": self._current_icon_path or "",
            },
            "colors": ["white"],
        }
        self.analysis_ready.emit(basic_info)
        self.show_detail_page.emit()

        threading.Thread(
            target=self._analyze_worker, args=(file,), daemon=True
        ).start()

    def _convert_bundle(self, file: str) -> str:
        from core.apks_converter import convert_apks_to_apk, is_apks
        from core.xapk_converter import convert_xapk_to_apk, is_xapk

        file_lower = file.lower()
        if file_lower.endswith(".xapk") or is_xapk(file):
            return convert_xapk_to_apk(
                file, log_callback=self.log_message.emit
            )
        if file_lower.endswith(".apks") or is_apks(file):
            return convert_apks_to_apk(
                file, log_callback=self.log_message.emit
            )
        return file

    def _analyze_worker(self, file: str) -> None:
        try:
            from scanner.app_classifier import AppDeepAnalyzer
            analyzer = AppDeepAnalyzer(file)
            findings = analyzer.analyze()
            summary = analyzer.get_summary()
            # Carry the downloaded store icon through to the detail header; if
            # there is none (e.g. a locally-imported APK), extract the APK's own
            # launcher icon so the header shows the real package icon instead of
            # the default fallback. Best-effort, off the UI thread.
            if not self._current_icon_path:
                try:
                    from core.apk_icon import extract_icon

                    self._current_icon_path = extract_icon(file)
                except Exception:  # noqa: BLE001 - cosmetic
                    self._current_icon_path = None
            if self._current_icon_path:
                summary["icon_path"] = self._current_icon_path
                try:
                    from core.apk_icon import cache_for_package

                    cache_for_package(
                        summary.get("package", ""), self._current_icon_path
                    )
                except Exception:  # noqa: BLE001 - cosmetic
                    pass
            from core.color_scheme import lp_colors_enabled, remap_findings

            lp_mode = lp_colors_enabled()
            colors = analyzer.get_colors(lp_mode=lp_mode)
            if lp_mode:
                findings = remap_findings(findings, lp_mode)

            self.last_findings = findings
            self.last_colors = colors
            self.last_package = summary.get("package", "")
            self.last_app_name = summary.get("app_name", "")
            self._last_summary = summary

            result = {
                "findings": findings,
                "summary": summary,
                "colors": colors,
            }
            self.analysis_ready.emit(result)

            if lp_mode:
                color_names = {
                    "green": t("colors.license"), "cyan": t("colors.ads"),
                    "yellow": t("colors.custom_patch"),
                    "purple": t("colors.iap"),
                    "magenta": t("colors.system_boot"),
                    "orange": t("colors.system"),
                    "red": t("colors.protected"),
                }
            else:
                color_names = {
                    "green": t("colors.license"), "blue": t("colors.ads"),
                    "yellow": t("colors.custom_patch"),
                    "purple": t("colors.system_boot"),
                    "orange": t("colors.system"),
                    "red": t("colors.protected"),
                }
            names = ", ".join(
                color_names.get(c, c) for c in colors
            )
            self.log_message.emit(
                t("app_controller.analysis_done", features=names)
            )
            for f in findings:
                self.log_message.emit(
                    f"    • {f.get('title', '?')}: "
                    f"{f.get('description', '')}"
                )

            self._show_smart_suggestions(findings)
        except Exception as e:
            self.log_message.emit(t("app_controller.analysis_error", error=e))
            logger.exception("Analysis failed")

    def _show_smart_suggestions(self, findings: list[dict]) -> None:
        self._suggest_signal.emit(findings)

    def _handle_suggestions_on_main(self, findings: list[dict]) -> None:
        # Compute an adaptive, evidence-bound recommendation plan (pure) and
        # surface it to the UI. Advisory only — the user still presses Apply.
        try:
            from core.patch_recommender import recommend

            plan = recommend(findings)
            self.last_plan = plan
            self.recommendations_ready.emit(plan)
        except Exception as e:  # noqa: BLE001 - never break analysis
            logger.debug("Recommendation failed: %s", e)

    # ============================================================
    # PIPELINE
    # ============================================================
    def run_pipeline(
        self,
        mode: str,
        key_type: str = "testkey",
        forced_package_id: int | None = None,
        fast_mode: bool = True,
        use_gda: bool = True,
    ) -> None:
        if not self.apk_path:
            QMessageBox.warning(
                self.window, t("app_controller.no_apk_title"),
                t("app_controller.no_apk_msg"),
            )
            return

        if forced_package_id is not None and (
            not isinstance(forced_package_id, int)
            or forced_package_id <= 0
        ):
            forced_package_id = None

        signals = PipelineSignals()
        signals.progress.connect(
            lambda c, t: self.progress_update.emit(c, t)
        )
        signals.step.connect(self.step_update.emit)
        signals.status.connect(self.log_message.emit)
        signals.finished.connect(self._on_pipeline_finished)
        signals.safety_prompt.connect(
            self.safety_prompt_requested.emit
        )

        self.log_message.emit(t("app_controller.starting_pipeline", mode=mode))
        self.show_detail_page.emit()

        from main import run_pipeline

        def _worker():
            try:
                success, out, _ = run_pipeline(
                    self.apk_path,
                    mode=mode,
                    log_callback=self.log_message.emit,
                    key_type=key_type,
                    forced_package_id=forced_package_id,
                    fast_mode=fast_mode,
                    use_gda=use_gda,
                    apktool_jobs=4,
                    apktool_memory="4096m",
                    signals=signals,
                )
                signals.finished.emit(success, out if out else "")
            except Exception as e:
                self.log_message.emit(f"[!] Pipeline exception: {e}")
                logger.exception("Pipeline crashed")
                signals.finished.emit(False, "")

        threading.Thread(target=_worker, daemon=True).start()

    def _on_pipeline_finished(self, success: bool, output: str) -> None:
        self.progress_hide.emit()

        # Cleanup env vars sau pipeline
        for key in (
            "LP_PERMS_TO_REMOVE",
            "LP_CLONE_PACKAGE", "LP_CLONE_APP_NAME",
            "LP_CUSTOM_PATCH",
            "LP_RESIGN_KEY_TYPE", "LP_RESIGN_FORCED_ID",
        ):
            os.environ.pop(key, None)

        if success:
            self.log_message.emit(
                t("app_controller.pipeline_success", output=output)
            )
            self.status_message.emit(t("app_controller.pipeline_success_status", output=output))
        else:
            self.log_message.emit(t("app_controller.pipeline_failed"))
            self.status_message.emit(t("app_controller.pipeline_failed_status"))

    # ============================================================
    # MENU OF PATCHES
    # ============================================================
    def reemit_analysis(self) -> None:
        """Re-emit the last analysis so the detail page re-renders.

        Used on language switch: the raw (English) findings are kept in
        ``last_findings`` and localized at display time, so re-emitting
        re-translates the open detail page without re-running the scanner.
        """
        if not self._last_summary:
            return
        self.analysis_ready.emit({
            "findings": self.last_findings,
            "summary": self._last_summary,
            "colors": self.last_colors,
        })

    def open_menu_of_patches(
        self, pkg: str, app_name: str,
        colors: list[str], findings: list[dict] | None = None,
        use_tree: bool = False,
    ) -> None:
        findings = findings or []
        from core.findings_i18n import localize_findings

        findings = localize_findings(findings)
        dlg: Any
        if use_tree:
            from .menu_of_patches_tree import MenuOfPatchesTreeDialog
            dlg = MenuOfPatchesTreeDialog(
                app_name, pkg, colors, findings, self.window
            )
        else:
            from .menu_of_patches import MenuOfPatchesDialog
            dlg = MenuOfPatchesDialog(
                app_name, pkg, colors, findings, self.window
            )
        dlg.action_requested.connect(
            lambda action: self._handle_menu_action(action, findings)
        )
        dlg.exec()

    def on_app_double_click(self, item) -> None:
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        self.open_menu_of_patches(
            data["package"],
            data["name"],
            data["colors"],
            data.get("findings", []),
        )

    # ============================================================
    # CENTRAL MENU ACTION HANDLER
    # ============================================================
    def _handle_menu_action(
        self, action: str, findings: list[dict] | None = None,
    ) -> None:
        """Central handler cho mọi menu action."""
        self.log_message.emit(f"[*] [Menu] action='{action}'")

        # === Rebuild / multi-patch ===
        if action in ("open_rebuild", "multi_patch"):
            self.open_rebuild_dialog(
                preselected=None
                if action == "open_rebuild" else "multi_patch"
            )
            return

        # === Special dialogs ===
        if action in ("change_perms", "manage_permissions"):
            self.log_message.emit(
                t("app_controller.open_permission_picker")
            )
            self._open_permission_picker()
            return

        if action == "resign":
            self.log_message.emit(
                t("app_controller.open_resign")
            )
            self._open_resign_dialog()
            return

        if action in ("clone", "clone_app"):
            self.log_message.emit(t("app_controller.open_clone"))
            self._open_clone_dialog()
            return

        # === Dedicated Tweaks & Network picker ===
        if action == "open_tweaks":
            self._open_tweaks_dialog()
            return

        # === Rebuild with specific mode ===
        if (action.startswith("license:")
                or action.startswith("ads:")
                or action.startswith("iap:")):
            self._open_rebuild_with_mode(action)
            return
        if action in ("custom", "aidl_proxy",
                      "sig_disable", "sig_integrity",
                      "sig_fake_archive", "sig_killer"):
            self._open_rebuild_with_mode(action)
            return

        # === Direct actions ===
        if action == "remove_license":
            self.run_pipeline("license:auto")
        elif action == "remove_ads":
            self.run_pipeline("ads:remove")
        elif action == "iap_emulation":
            self.run_pipeline("iap:dex")
        elif action == "apply_custom_patch":
            self._apply_custom_patch()
        elif action == "compatible_patches":
            self.open_compatible_patches()
        elif action == "backup":
            self._backup_apk()
        elif action == "launch":
            self.log_message.emit(
                t("app_controller.launch_requires_adb")
            )
        elif action == "info":
            self.open_rebuild_dialog()
        else:
            self.log_message.emit(
                t("app_controller.unknown_action", action=action)
            )

    # ============================================================
    # REBUILD SUBMIT — CENTRAL INTERCEPT
    # ============================================================
    def _on_rebuild_submit(
        self, mode_string: str, dlg,
    ) -> None:
        """
        Nhận mode string từ RebuildTreeDialog.
        Nếu chứa special mode → mở dialog tương ứng.
        Ngược lại → chạy pipeline với normal modes.
        """
        self.log_message.emit(
            t("app_controller.rebuild_submit", modes=mode_string)
        )

        modes = [
            m.strip() for m in mode_string.split(",") if m.strip()
        ]
        if not modes:
            self.log_message.emit(t("app_controller.rebuild_no_mode"))
            return

        key_type = dlg.get_key_type() if dlg else "testkey"
        forced_id = (
            dlg.get_forced_package_id() if dlg else None
        )

        # Phân loại modes
        special = [m for m in modes if m in _SPECIAL_MODES]
        normal = [m for m in modes if m not in _SPECIAL_MODES]

        # Case 1: chỉ 1 special, không có normal → mở dialog
        if len(special) == 1 and not normal:
            self._dispatch_special_mode(special[0])
            return

        # Case 2: có special + normal → cảnh báo + chạy normal
        if special and normal:
            self.log_message.emit(
                t(
                    "app_controller.rebuild_mix_special",
                    special=special,
                    normal=normal,
                )
            )

        # Case 3: nhiều special → cảnh báo
        if len(special) > 1:
            self.log_message.emit(
                t(
                    "app_controller.rebuild_multi_special",
                    skipped=special[1:],
                )
            )
            self._dispatch_special_mode(special[0])
            return

        # Case 4: chạy normal
        if normal:
            self.run_pipeline(
                ",".join(normal),
                key_type=key_type,
                forced_package_id=forced_id,
            )

    def _dispatch_special_mode(self, mode: str) -> None:
        """Open the dialog corresponding to the special mode."""
        if mode == "change_perms":
            self.log_message.emit(
                t("app_controller.rebuild_open_picker")
            )
            self._open_permission_picker()
        elif mode == "resign":
            self.log_message.emit(
                t("app_controller.rebuild_open_resign")
            )
            self._open_resign_dialog()
        elif mode == "clone":
            self.log_message.emit(
                t("app_controller.rebuild_open_clone")
            )
            self._open_clone_dialog()

    # ============================================================
    # SPECIAL DIALOG WRAPPERS
    # ============================================================
    def _open_permission_picker(self) -> None:
        if not self.apk_path:
            QMessageBox.warning(
                self.window, t("app_controller.no_apk_title"),
                t("app_controller.no_apk_msg"),
            )
            return

        try:
            from .permission_picker_dialog import (
                PermissionPickerDialog,
            )
        except ImportError as e:
            QMessageBox.critical(
                self.window, t("app_controller.missing_module"),
                t(
                    "app_controller.load_module_failed",
                    module="permission_picker_dialog",
                    error=e,
                ),
            )
            return

        self.log_message.emit(
            t("app_controller.picker_loading")
        )

        try:
            dlg = PermissionPickerDialog(
                self.apk_path,
                package=self.last_package,
                app_name=self.last_app_name,
                parent=self.window,
            )
        except Exception as e:
            QMessageBox.critical(
                self.window, t("app_controller.error_title"),
                t(
                    "app_controller.load_module_failed",
                    module="PermissionPickerDialog",
                    error=e,
                ),
            )
            logger.exception("PermissionPicker init failed")
            return

        self.log_message.emit(
            t("app_controller.picker_found", count=len(dlg.permissions))
        )

        if not dlg.exec():
            self.log_message.emit(t("app_controller.picker_cancelled"))
            return

        selected = dlg.get_selected_permissions()
        if not selected:
            self.log_message.emit(
                t("app_controller.picker_cancelled")
            )
            return

        # Bridge qua env var
        os.environ["LP_PERMS_TO_REMOVE"] = ",".join(selected)

        # Log chi tiết từng permission sẽ xóa
        self.log_message.emit(
            t("app_controller.picker_selected", count=len(selected))
        )
        for perm in selected:
            short = perm
            if len(short) > 60:
                short = "..." + short[-57:]
            self.log_message.emit(f"      • {short}")

        self.run_pipeline("change_perms")

    def _open_resign_dialog(self) -> None:
        if not self.apk_path:
            QMessageBox.warning(
                self.window, t("app_controller.no_apk_title"),
                t("app_controller.no_apk_msg"),
            )
            return

        try:
            from .resign_dialog import ResignDialog
        except ImportError as e:
            QMessageBox.critical(
                self.window, t("app_controller.missing_module"),
                t(
                    "app_controller.load_module_failed",
                    module="resign_dialog",
                    error=e,
                ),
            )
            return

        dlg = ResignDialog(
            self.last_app_name or "APK", self.window,
        )
        if not dlg.exec():
            return

        self.run_pipeline(
            "resign",
            key_type=dlg.get_key_type(),
            forced_package_id=dlg.get_forced_package_id(),
        )

    def _open_clone_dialog(self) -> None:
        if not self.apk_path:
            QMessageBox.warning(
                self.window, t("app_controller.no_apk_title"),
                t("app_controller.no_apk_msg"),
            )
            return

        try:
            from .clone_dialog import CloneDialog
        except ImportError as e:
            QMessageBox.critical(
                self.window, t("app_controller.missing_module"),
                t(
                    "app_controller.load_module_failed",
                    module="clone_dialog",
                    error=e,
                ),
            )
            return

        dlg = CloneDialog(
            self.last_app_name or "APK",
            self.last_package or "com.unknown",
            self.window,
        )
        if not dlg.exec():
            return

        os.environ["LP_CLONE_PACKAGE"] = dlg.get_new_package()
        os.environ["LP_CLONE_APP_NAME"] = dlg.get_new_name()
        self.run_pipeline("clone")

    def _open_rebuild_with_mode(self, mode: str) -> None:
        if not self.apk_path:
            QMessageBox.warning(
                self.window, t("app_controller.no_apk_title"),
                t("app_controller.no_apk_msg"),
            )
            return
        from .rebuild_tree_dialog import RebuildTreeDialog
        dlg = RebuildTreeDialog(
            self.last_app_name or Path(self.apk_path).stem,
            self.last_package,
            preselected_action=mode,
            parent=self.window,
        )
        dlg.rebuild_requested.connect(
            lambda m, d=dlg: self._on_rebuild_submit(m, d)
        )
        dlg.exec()

    def open_rebuild_dialog(
        self, preselected: str | None = None,
    ) -> None:
        if not self.apk_path:
            QMessageBox.warning(
                self.window, t("app_controller.no_apk_title"),
                t("app_controller.no_apk_msg_browse"),
            )
            return
        from .rebuild_tree_dialog import RebuildTreeDialog
        dlg = RebuildTreeDialog(
            self.last_app_name or Path(self.apk_path).stem,
            self.last_package,
            preselected_action=preselected,
            parent=self.window,
        )
        dlg.rebuild_requested.connect(
            lambda m, d=dlg: self._on_rebuild_submit(m, d)
        )
        dlg.exec()

    def open_recommended_patches(self, keys: list[str] | None = None) -> None:
        """Open the Menu of Patches with the recommended modes pre-selected.

        Advisory: the dialog opens with the recommendation's ``select_key`` set
        already ticked; the user reviews and presses Build/Apply. Nothing runs
        automatically.
        """
        if not self.apk_path:
            QMessageBox.warning(
                self.window, t("app_controller.no_apk_title"),
                t("app_controller.no_apk_msg_browse"),
            )
            return
        if keys is None:
            plan = getattr(self, "last_plan", None)
            keys = list(plan.selectable_keys) if plan else []
        from .rebuild_tree_dialog import RebuildTreeDialog
        dlg = RebuildTreeDialog(
            self.last_app_name or Path(self.apk_path).stem,
            self.last_package,
            preselected_keys=keys,
            parent=self.window,
        )
        dlg.rebuild_requested.connect(
            lambda m, d=dlg: self._on_rebuild_submit(m, d)
        )
        dlg.exec()

    def _open_tweaks_dialog(
        self, preselected: str | None = None,
    ) -> None:
        if not self.apk_path:
            QMessageBox.warning(
                self.window, t("app_controller.no_apk_title"),
                t("app_controller.no_apk_msg_browse"),
            )
            return
        from .tweaks_dialog import TweaksDialog
        dlg = TweaksDialog(
            self.last_app_name or Path(self.apk_path).stem,
            self.last_package,
            preselected_action=preselected,
            parent=self.window,
        )
        dlg.tweaks_requested.connect(
            lambda m: self._on_rebuild_submit(m, None)
        )
        dlg.exec()

    def handle_detail_action(self, action: str) -> None:
        self._handle_menu_action(action)

    def _apply_custom_patch(self) -> None:
        if not self.apk_path:
            QMessageBox.warning(
                self.window, t("app_controller.no_apk_title"),
                t("app_controller.no_apk_msg"),
            )
            return
        patch_file, _ = QFileDialog.getOpenFileName(
            self.window, t("app_controller.custom_patch_title"), "",
            "Patch files (*.txt *.lpzip);;All files (*.*)",
        )
        if not patch_file:
            return
        os.environ["LP_CUSTOM_PATCH"] = patch_file
        self.run_pipeline("custom")

    def _current_identity(self):
        from patcher.patch_matcher import AppIdentity

        package = self.last_package or ""
        version = str(self._last_summary.get("version", ""))
        name = self.last_app_name or ""
        if not package and self.apk_path:
            try:
                from androguard.core.apk import APK
                package = APK(self.apk_path).get_package() or ""
            except Exception:
                package = ""
        return AppIdentity(package=package, name=name, version=version)

    def open_compatible_patches(self) -> None:
        """Discover compatible custom patches for the loaded APK.

        Identity resolution (``APK.get_package()`` reads the APK from disk) is
        deferred to a worker thread so the local-file androguard parse never
        blocks the UI thread.
        """
        if not self.apk_path:
            QMessageBox.warning(
                self.window, t("app_controller.no_apk_title"),
                t("app_controller.no_apk_msg"),
            )
            return
        self.log_message.emit(t("compatible_patches.searching"))
        threading.Thread(
            target=self._compatible_worker, daemon=True
        ).start()

    def _compatible_worker(self) -> None:
        try:
            identity = self._current_identity()
            if not identity.package and not identity.name:
                self.log_message.emit(t("compatible_patches.no_identity"))
                return
            from patcher.patch_index import PatchIndex

            index = PatchIndex(log_callback=self._safe_log)
            matches = index.find_for_package(identity)
        except Exception as e:
            logger.exception("Compatible-patch discovery failed")
            self.log_message.emit(
                t("compatible_patches.error", error=e)
            )
            matches = []
        self.compatible_patches_ready.emit(matches)

    def _safe_log(self, message: str) -> None:
        """Log callback safe to call from a worker thread."""
        self.log_message.emit(message)

    def download_and_apply_patch(self, url: str) -> None:
        """Download a custom patch by URL and apply it via the pipeline."""
        if not self.apk_path:
            QMessageBox.warning(
                self.window, t("app_controller.no_apk_title"),
                t("app_controller.no_apk_msg"),
            )
            return
        from patcher.custom_patch_downloader import CustomPatchDownloader

        self.log_message.emit(t("compatible_patches.downloading", url=url))
        downloader = CustomPatchDownloader(log_callback=self._safe_log)
        path = downloader.download_patch(url)
        if not path:
            self.log_message.emit(
                t("compatible_patches.download_failed", url=url)
            )
            return
        self.log_message.emit(t("compatible_patches.applied", path=path))
        os.environ["LP_CUSTOM_PATCH"] = path
        self.run_pipeline("custom")

    def _backup_apk(self) -> None:
        if not self.apk_path:
            QMessageBox.warning(
                self.window, t("app_controller.no_apk_title"),
                t("app_controller.no_apk_msg"),
            )
            return
        import shutil
        backup_dir = os.path.join(
            os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))
            ), "workspace", "backups",
        )
        os.makedirs(backup_dir, exist_ok=True)
        dst = os.path.join(backup_dir, Path(self.apk_path).name)
        try:
            shutil.copy2(self.apk_path, dst)
            self.log_message.emit(f"[✔] Backup: {dst}")
        except Exception as e:
            self.log_message.emit(f"[!] Backup failed: {e}")

    # ============================================================
    # PER-APP ACTIONS (backup / reinstall via ADB)
    # ============================================================
    def backup_app(self, package: str, name: str) -> None:
        """Pull the installed APK from the device into workspace/backups."""
        from core import device_bridge

        if not device_bridge.list_devices():
            QMessageBox.warning(
                self.window, t("app_controller.no_apk_title"),
                t("app_controller.no_device_msg"),
            )
            return
        backup_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "workspace", "backups",
        )
        os.makedirs(backup_dir, exist_ok=True)
        dst = os.path.join(backup_dir, f"{package}.apk")
        ok, out = device_bridge.run_shell(
            f"pm path {package}", timeout=15
        )
        if not ok or not out:
            self.log_message.emit(
                t("app_controller.backup_failed", reason=out or "pm path failed")
            )
            return
        # First base APK path from `pm path`.
        apk_line = next(
            (ln for ln in out.splitlines() if ln.startswith("package:")),
            "",
        )
        remote = apk_line.split(":", 1)[1].strip() if apk_line else ""
        if not remote:
            self.log_message.emit(t("app_controller.backup_failed", reason="no path"))
            return
        # Use adb pull (binary-safe) rather than `cat` over shell.
        import subprocess
        try:
            proc = subprocess.run(
                ["adb", "pull", remote, dst],
                capture_output=True, text=True, timeout=120,
            )
            if proc.returncode == 0:
                self.log_message.emit(
                    t("app_controller.backup_ok", path=dst)
                )
            else:
                self.log_message.emit(
                    t("app_controller.backup_failed", reason=proc.stderr or "pull failed")
                )
        except Exception as e:
            self.log_message.emit(t("app_controller.backup_failed", reason=str(e)))

    def reinstall_app(self, package: str, name: str) -> None:
        """Reinstall the app from the backup copy via ADB."""
        from core import device_bridge

        backup_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "workspace", "backups",
        )
        apk = os.path.join(backup_dir, f"{package}.apk")
        if not os.path.exists(apk):
            QMessageBox.information(
                self.window, t("app_controller.no_apk_title"),
                t("app_controller.reinstall_no_backup", package=package),
            )
            return
        try:
            device_bridge.install_apk(apk)
            self.log_message.emit(
                t("app_controller.reinstall_ok", package=package)
            )
        except Exception as e:
            self.log_message.emit(
                t("app_controller.reinstall_failed", reason=str(e))
            )

    # ============================================================
    # WORKSPACE
    # ============================================================
    def open_workspace(self) -> None:
        import subprocess
        workspace = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "workspace",
        )
        if not os.path.exists(workspace):
            QMessageBox.information(
                self.window, t("app_controller.workspace_title"),
                t("app_controller.workspace_missing", path=workspace),
            )
            return
        if sys.platform == "win32":
            os.startfile(workspace)
        elif sys.platform == "darwin":
            subprocess.run(["open", workspace])
        else:
            subprocess.run(["xdg-open", workspace])

    # ============================================================
    # APP LIST
    # ============================================================
    def load_device_apps(self) -> None:
        """Kick off an off-UI-thread ADB package list, then apply on UI thread."""
        threading.Thread(target=self._device_apps_worker, daemon=True).start()

    def _device_apps_worker(self) -> None:
        try:
            apps = get_installed_apps()
        except Exception as e:
            self.log_message.emit(t("app_controller.load_apps_failed", error=e))
            apps = []

        # Drop entries with a blank name or package so the list never shows
        # empty/placeholder rows.
        apps = [
            app for app in apps
            if str(app.get("name", "")).strip()
            and str(app.get("package", "")).strip()
        ]
        # Marshal back to the UI thread (widget access must happen there).
        self.device_apps_ready.emit(apps)

    def _apply_device_apps(self, apps: list[dict]) -> None:
        """Runs on the UI thread: populate the app list from fetched apps."""
        if not apps:
            self.log_message.emit(
                t("app_controller.no_adb_demo")
            )
            # Demo apps are opt-in only (LP_UI_DEMO_APPS=1) so a fresh machine
            # with no device shows an honest empty list instead of fake apps.
            if os.environ.get(
                "LP_UI_DEMO_APPS", ""
            ).strip().lower() in ("1", "true", "yes", "on"):
                self._load_demo_apps()
            return

        for app in apps:
            colors = self._quick_classify(app["package"])
            icon_path = None
            try:
                from core.apk_icon import cached_for_package

                icon_path = cached_for_package(app["package"])
            except Exception:  # noqa: BLE001 - cosmetic
                icon_path = None
            self.window.app_list.add_app(
                app["name"], app["package"], colors, icon_path=icon_path
            )

        self.log_message.emit(
            t("app_controller.apps_loaded", count=len(apps))
        )

    def _quick_classify(self, package: str) -> list[str]:
        from core.color_scheme import lp_colors_enabled

        lp_mode = lp_colors_enabled()
        pkg = package.lower()
        colors: list[str] = []
        if any(k in pkg for k in (
            "google", "facebook", "unity", "game",
            "applovin", "ads", "admob",
        )):
            colors.append("cyan" if lp_mode else "blue")
        if any(k in pkg for k in ("pro", "premium", "paid", "license")):
            colors.append("green")
        if pkg.startswith(("com.android.", "com.google.android.")):
            colors = ["orange" if lp_mode else "purple"]
        return colors or ["white"]

    def _load_demo_apps(self) -> None:
        demo = [
            ("Minecraft Trial", "com.mojang.minecrafttrial",
             ["green", "blue"]),
            ("Instagram", "com.instagram.android", ["blue"]),
            ("Pro PDF Editor", "com.pro.pdfeditor.paid", ["green"]),
            ("System UI", "com.android.systemui", ["purple"]),
            ("Subway Surfers", "com.kiloo.subwaysurf",
             ["blue", "yellow"]),
            ("Nova Launcher Prime",
             "com.teslacoilsw.launcher.prime", ["green"]),
            ("Spotify Music", "com.spotify.music", ["blue"]),
            ("Solid Explorer", "pl.solidexplorer2",
             ["green", "yellow"]),
        ]
        # Filter blank name/package as a safeguard (Issue #5).
        demo = [
            (name, pkg, colors) for name, pkg, colors in demo
            if name.strip() and pkg.strip()
        ]
        for name, pkg, colors in demo:
            self.window.app_list.add_app(name, pkg, colors)
        self.log_message.emit(
            t("app_controller.demo_loaded", count=len(demo))
        )

    # ============================================================
    # DOWNLOAD APK
    # ============================================================
    def download_apk_dialog(self) -> None:
        from ui.download_apk_dialog import DownloadApkDialog

        dlg = DownloadApkDialog(
            self.window,
            log_callback=self.log_message.emit,
        )
        dlg.download_requested.connect(
            lambda package, source, url: self._execute_download(
                dlg, package, url, source
            )
        )
        dlg.exec()

    def _on_download_ready(self, apk_path: str) -> None:
        self.status_message.emit(
            t("app_controller.downloaded", name=Path(apk_path).name)
        )
        self.load_apk(apk_path)

    def _on_download_error(self, message: str) -> None:
        QMessageBox.warning(
            self.window,
            t("app_controller.download_failed_title"),
            message,
        )

    def _execute_download(
        self, dialog: QDialog, package: str,
        direct_url: str, source: str,
    ) -> None:
        if not package and not direct_url:
            QMessageBox.warning(
                self.window, t("app_controller.error_title"),
                t("app_controller.download_missing_input"),
            )
            return

        from core.apk_downloader import APKDownloader
        downloader = APKDownloader(log_callback=self.log_message.emit)
        dialog.accept()

        def _worker():
            try:
                apk_path = None
                resolved = None
                resolve_source = "play"
                if direct_url:
                    apk_path = downloader.download_from_direct_url(
                        direct_url
                    )
                else:
                    resolve_source = (
                        "fdroid" if source == "fdroid" else "play"
                    )
                    resolved = downloader.resolve_package(
                        package, source=resolve_source
                    )
                    if not resolved:
                        self.download_error.emit(t(
                            "app_controller.download_resolve_failed",
                            query=package,
                        ))
                        return
                    if source == "apkpure_xapk":
                        apk_path = downloader.download_from_apkpure(
                            resolved, kind="xapk"
                        )
                    elif source == "fdroid":
                        apk_path = downloader.download_from_fdroid(
                            resolved
                        )
                    else:
                        apk_path = downloader.download_from_apkpure(
                            resolved
                        )

                if apk_path:
                    # Best-effort: fetch the store icon alongside the APK so
                    # the analyzer can show the real app icon (non-fatal).
                    icon_pkg = resolved or package
                    if icon_pkg:
                        try:
                            info = downloader.get_app_info(
                                icon_pkg, source=resolve_source
                            )
                            icon_url = (info or {}).get("icon", "")
                            if icon_url:
                                self._pending_icon_path = (
                                    downloader.download_icon(
                                        icon_url, icon_pkg
                                    )
                                )
                        except Exception:  # noqa: BLE001 - cosmetic
                            logger.debug("Icon fetch failed", exc_info=True)
                    self.download_ready.emit(apk_path)
                else:
                    self.download_error.emit(
                        t("app_controller.download_failed_msg")
                    )
            except Exception as e:
                self.download_error.emit(str(e))

        threading.Thread(target=_worker, daemon=True).start()
