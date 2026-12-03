"""Entry point cho GUI — chạy LP-PC Suite với giao diện đồ họa."""
from __future__ import annotations

import contextlib
import logging
import os
import sys

# Đảm bảo src/ trong path
_SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)


# =============================================================
# UTILITIES: UTF-8 + LOG SILENCE + DPI
# Gọi TRƯỚC mọi import khác
# =============================================================
def _ensure_utf8_console() -> None:
    """Windows cmd.exe cp1252 → UTF-8."""
    if sys.platform != "win32":
        return
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is None:
            continue
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        with contextlib.suppress(Exception):
            reconfigure(encoding="utf-8", errors="replace")


def _silence_androguard() -> None:
    """Silence androguard logs (loguru + stdlib fallback)."""
    if os.environ.get("LP_ANDROGUARD_LOG", "").strip().lower() in (
        "1", "true", "yes", "on"
    ):
        return

    try:
        from loguru import logger as _loguru
        _loguru.disable("androguard")
    except ImportError:
        pass
    except Exception:
        pass

    for name in list(logging.root.manager.loggerDict.keys()):
        if name == "androguard" or name.startswith("androguard."):
            lg = logging.getLogger(name)
            lg.setLevel(logging.CRITICAL)
            lg.propagate = False
            lg.disabled = True

    _ag = logging.getLogger("androguard")
    _ag.setLevel(logging.CRITICAL)
    _ag.propagate = False


def _silence_noisy_libs() -> None:
    for noisy, level in (
        ("urllib3", logging.WARNING),
        ("requests", logging.WARNING),
        ("asyncio", logging.WARNING),
        ("PIL", logging.WARNING),
    ):
        logging.getLogger(noisy).setLevel(level)


def _setup_high_dpi() -> None:
    """
    High-DPI hints TRƯỚC QApplication.

    PyQt6 tự enable AA_EnableHighDpiScaling. Chúng ta chỉ cần set
    rounding policy + env var cho phép scale 125%/150% Windows.
    """
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    os.environ.setdefault("QT_SCALE_FACTOR_ROUNDING_POLICY", "PassThrough")

    # App-level attribute (nếu chưa tạo QApplication)
    try:
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QGuiApplication
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    except Exception:
        pass


def _setup_environment() -> None:
    _ensure_utf8_console()
    _silence_androguard()
    _silence_noisy_libs()


def _find_venv_python() -> str | None:
    """Return the project venv interpreter when it differs from the current one."""
    if sys.platform != "win32":
        return None
    candidate = os.path.join(
        os.path.dirname(_SRC_DIR), ".venv", "Scripts", "python.exe"
    )
    if not os.path.isfile(candidate):
        return None
    if os.path.normcase(os.path.abspath(sys.executable)) == os.path.normcase(
        os.path.abspath(candidate)
    ):
        return None
    return candidate


def _relaunch_with_venv() -> None:
    """Re-exec with the project venv when the current interpreter lacks PyQt6."""
    try:
        import PyQt6  # noqa: F401
        return
    except ImportError:
        pass

    venv_python = _find_venv_python()
    if venv_python is None:
        return

    os.execv(
        venv_python,
        [venv_python, os.path.abspath(__file__), *sys.argv[1:]],
    )


if __name__ == "__main__":
    _relaunch_with_venv()


# Gọi ngay khi module load
_setup_environment()


from PyQt6.QtCore import QObject, pyqtSignal  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from core.smali_utils import JSON_FAST, RE_ENGINE  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.styles import MATERIAL_DARK_STYLE  # noqa: E402

logger = logging.getLogger(__name__)


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )
    _silence_androguard()
    _silence_noisy_libs()


class _UpdaterBridge(QObject):
    update_available = pyqtSignal(object)


class _ToolSetupBridge(QObject):
    failed = pyqtSignal(list)


def _check_for_updates(bridge: _UpdaterBridge, window: MainWindow) -> None:
    from core.github_updater import GitHubUpdater

    def _on_result(info):
        bridge.update_available.emit(info)

    GitHubUpdater().check_async(_on_result)


def _show_update_dialog(window: MainWindow, info) -> None:
    if info is None:
        return
    from PyQt6.QtCore import Qt, QUrl
    from PyQt6.QtGui import QDesktopServices
    from PyQt6.QtWidgets import QMessageBox

    from core.i18n import t

    msg = QMessageBox(window)
    msg.setWindowTitle(t("run_gui.update_title"))
    msg.setTextFormat(Qt.TextFormat.RichText)
    msg.setText(info.to_html())
    msg.setStandardButtons(
        QMessageBox.StandardButton.Open | QMessageBox.StandardButton.Close
    )
    open_btn = msg.button(QMessageBox.StandardButton.Open)
    if open_btn is not None:
        open_btn.setText(t("run_gui.update_open"))
    close_btn = msg.button(QMessageBox.StandardButton.Close)
    if close_btn is not None:
        close_btn.setText(t("run_gui.update_later"))

    if msg.exec() == QMessageBox.StandardButton.Open and info.download_url:
        QDesktopServices.openUrl(QUrl(info.download_url))


def _auto_install_tools(window: MainWindow) -> None:
    """Download missing Java tools in the background; report failures."""
    import threading

    from core.tool_setup import ensure_tools, failed_tools

    def _notify(failed: list[str]) -> None:
        from PyQt6.QtWidgets import QMessageBox

        from core.i18n import t

        box = QMessageBox(window)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(t("tools.setup_title"))
        box.setText(t("tools.setup_failed", tools=", ".join(failed)))
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.exec()

    bridge = _ToolSetupBridge()
    bridge.failed.connect(_notify)

    def worker() -> None:
        try:
            result = ensure_tools(log=logger.info)
        except Exception as e:  # noqa: BLE001
            logger.warning("Tool setup failed: %s", e)
            return
        failed = failed_tools(result)
        if failed:
            logger.warning(
                "Tools missing after setup: %s", ", ".join(failed)
            )
            bridge.failed.emit(failed)

    threading.Thread(target=worker, daemon=True).start()


def main() -> int:
    _setup_environment()
    _setup_high_dpi()
    setup_logging()

    print(f"[i] Regex engine: {RE_ENGINE}")
    print(f"[i] Fast JSON:   {JSON_FAST}")

    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    # Apply the persisted appearance (base font size / family / theme) so the
    # Font setting in the in-app Settings page is honoured at launch too.
    try:
        from core.settings_io import read_active_config
        from ui.styles import build_stylesheet

        _ui = read_active_config().get("ui", {})
        _font_size = int(_ui.get("font_size", 14))
        _font_family = _ui.get("font_family") or "Segoe UI"
        _theme = _ui.get("theme", "dark")
        app.setStyleSheet(build_stylesheet(_font_size, _theme, _font_family))
        from PyQt6.QtGui import QFont

        app.setFont(QFont(_font_family, _font_size))
    except Exception as e:  # noqa: BLE001
        logger.warning("Apply persisted appearance failed: %s", e)
        app.setStyleSheet(MATERIAL_DARK_STYLE)

    from ui.exception_hook import install_gui_exception_hook
    install_gui_exception_hook()

    window = MainWindow()
    window.show()

    bridge = _UpdaterBridge()
    bridge.update_available.connect(
        lambda info: _show_update_dialog(window, info)
    )

    from PyQt6.QtCore import QTimer
    QTimer.singleShot(1000, lambda: _check_for_updates(bridge, window))
    QTimer.singleShot(1200, lambda: _auto_install_tools(window))

    return app.exec()


if __name__ == "__main__":
    _setup_environment()
    sys.exit(main())
