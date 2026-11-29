"""
Permission Picker — dialog chọn permissions để xóa.

v4 (2026):
  - Robust classifier: full name + short name + progressive suffix.
  - Panel "Sẽ bị xóa" hiển thị list permission đã chọn.
  - Confirmation dialog chi tiết trước khi apply.
  - Fixed: checkbox render đúng (bỏ AutoTristate).
"""
from __future__ import annotations

import logging
import os

from androguard.core.apk import APK
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from core.i18n import t

logger = logging.getLogger(__name__)


# ============================================================
# PERMISSION DATABASE (key = SHORT name)
# ============================================================
_PERMISSION_DB: dict[str, tuple[str, str, str]] = {
    # ============ DANGEROUS: LOCATION ============
    "ACCESS_FINE_LOCATION": ("📍", "dangerous", "Precise GPS location"),
    "ACCESS_COARSE_LOCATION": ("📍", "dangerous", "Approximate GPS location"),
    "ACCESS_BACKGROUND_LOCATION": ("📍", "dangerous", "Background location"),
    "ACCESS_MEDIA_LOCATION": ("📍", "dangerous", "Location from media metadata"),

    # ============ DANGEROUS: STORAGE ============
    "READ_EXTERNAL_STORAGE": ("📁", "dangerous", "Read external storage"),
    "WRITE_EXTERNAL_STORAGE": ("💾", "dangerous", "Write external storage"),
    "MANAGE_EXTERNAL_STORAGE": ("🗂️", "special", "Manage all external storage"),
    "READ_MEDIA_IMAGES": ("🖼️", "dangerous", "Read images (Android 13+)"),
    "READ_MEDIA_VIDEO": ("🎬", "dangerous", "Read video (Android 13+)"),
    "READ_MEDIA_AUDIO": ("🎵", "dangerous", "Read audio (Android 13+)"),
    "READ_MEDIA_VISUAL_USER_SELECTED": ("🖼️", "dangerous", "Read user-selected images"),

    # ============ DANGEROUS: CAMERA/MIC ============
    "CAMERA": ("📷", "dangerous", "Use camera"),
    "RECORD_AUDIO": ("🎤", "dangerous", "Record microphone audio"),

    # ============ DANGEROUS: CONTACTS ============
    "READ_CONTACTS": ("👥", "dangerous", "Read contacts"),
    "WRITE_CONTACTS": ("✏️", "dangerous", "Modify contacts"),
    "GET_ACCOUNTS": ("👤", "dangerous", "Read device accounts"),

    # ============ DANGEROUS: PHONE ============
    "READ_PHONE_STATE": ("📱", "dangerous", "Read phone state"),
    "READ_PHONE_NUMBERS": ("📱", "dangerous", "Read phone numbers"),
    "CALL_PHONE": ("📞", "dangerous", "Make phone calls"),
    "ANSWER_PHONE_CALLS": ("📞", "dangerous", "Answer phone calls"),
    "READ_CALL_LOG": ("📜", "dangerous", "Read call history"),
    "WRITE_CALL_LOG": ("📝", "dangerous", "Modify call history"),
    "ADD_VOICEMAIL": ("📧", "dangerous", "Add voicemail"),
    "USE_SIP": ("☎️", "dangerous", "Make SIP VoIP calls"),
    "PROCESS_OUTGOING_CALLS": ("📤", "dangerous", "Process outgoing calls"),
    "ACCEPT_HANDOVER": ("📞", "dangerous", "Accept call handover"),

    # ============ DANGEROUS: SMS/MMS ============
    "READ_SMS": ("💬", "dangerous", "Read SMS messages"),
    "SEND_SMS": ("✉️", "dangerous", "Send SMS"),
    "RECEIVE_SMS": ("📨", "dangerous", "Receive SMS"),
    "RECEIVE_MMS": ("📩", "dangerous", "Receive MMS"),
    "RECEIVE_WAP_PUSH": ("📬", "dangerous", "Receive WAP push"),

    # ============ DANGEROUS: CALENDAR ============
    "READ_CALENDAR": ("📅", "dangerous", "Read calendar"),
    "WRITE_CALENDAR": ("🗓️", "dangerous", "Modify calendar"),

    # ============ DANGEROUS: SENSORS ============
    "BODY_SENSORS": ("❤️", "dangerous", "Body sensors"),
    "BODY_SENSORS_BACKGROUND": ("❤️", "dangerous", "Body sensors (background)"),
    "ACTIVITY_RECOGNITION": ("🏃", "dangerous", "Activity recognition"),

    # ============ DANGEROUS: NEARBY / BT ============
    "BLUETOOTH_CONNECT": ("📶", "dangerous", "Connect Bluetooth"),
    "BLUETOOTH_SCAN": ("🔍", "dangerous", "Scan Bluetooth"),
    "BLUETOOTH_ADVERTISE": ("📢", "dangerous", "Advertise Bluetooth"),
    "NEARBY_WIFI_DEVICES": ("📡", "dangerous", "Nearby WiFi devices"),
    "UWB_RANGING": ("📡", "dangerous", "UWB ranging"),

    # ============ DANGEROUS: NOTIFICATIONS ============
    "POST_NOTIFICATIONS": ("🔔", "dangerous", "Post notifications (Android 13+)"),

    # ============ SPECIAL ============
    "WRITE_SETTINGS": ("⚙️", "special", "Modify system settings"),
    "SYSTEM_ALERT_WINDOW": ("🪟", "special", "Draw overlay over other apps"),
    "PACKAGE_USAGE_STATS": ("📊", "special", "Read app usage history"),
    "REQUEST_INSTALL_PACKAGES": ("📦", "special", "Request installing other APKs"),
    "REQUEST_DELETE_PACKAGES": ("🗑️", "special", "Request deleting other APKs"),
    "SCHEDULE_EXACT_ALARM": ("⏰", "special", "Schedule exact alarms"),
    "USE_EXACT_ALARM": ("⏰", "special", "Use exact alarms"),
    "REQUEST_IGNORE_BATTERY_OPTIMIZATIONS": ("🔋", "special", "Ignore battery optimizations"),

    # ============ NORMAL: NETWORK ============
    "INTERNET": ("🌐", "normal", "⚠️ Internet access — removing may break the app"),
    "ACCESS_NETWORK_STATE": ("📶", "normal", "Check network state"),
    "ACCESS_WIFI_STATE": ("📡", "normal", "Check WiFi state"),
    "CHANGE_WIFI_STATE": ("📡", "normal", "Toggle WiFi"),
    "CHANGE_NETWORK_STATE": ("🔌", "normal", "Change network state"),
    "CHANGE_WIFI_MULTICAST_STATE": ("📡", "normal", "WiFi multicast"),
    "ACCESS_LOCATION_EXTRA_COMMANDS": ("📍", "normal", "Extra location commands"),

    # ============ NORMAL: SYSTEM ============
    "VIBRATE": ("📳", "normal", "Vibrate device"),
    "WAKE_LOCK": ("🔓", "normal", "Keep device awake"),
    "RECEIVE_BOOT_COMPLETED": ("🚀", "normal", "Run at boot"),
    "FOREGROUND_SERVICE": ("🎯", "normal", "Run foreground service"),
    "FOREGROUND_SERVICE_DATA_SYNC": ("🔄", "normal", "FG sync data"),
    "FOREGROUND_SERVICE_MEDIA_PLAYBACK": ("▶️", "normal", "FG media"),
    "FOREGROUND_SERVICE_LOCATION": ("📍", "normal", "FG location"),
    "FOREGROUND_SERVICE_CONNECTED_DEVICE": ("🔗", "normal", "FG device"),
    "FOREGROUND_SERVICE_MEDIA_PROJECTION": ("📺", "normal", "FG projection"),
    "FOREGROUND_SERVICE_PHONE_CALL": ("📞", "normal", "FG phone call"),

    # ============ NORMAL: MISC ============
    "SET_WALLPAPER": ("🖼️", "normal", "Set wallpaper"),
    "SET_WALLPAPER_HINTS": ("🖼️", "normal", "Wallpaper hints"),
    "EXPAND_STATUS_BAR": ("📊", "normal", "Expand status bar"),
    "KILL_BACKGROUND_PROCESSES": ("🛑", "normal", "Kill background processes"),
    "REORDER_TASKS": ("📋", "normal", "Reorder tasks"),
    "GET_TASKS": ("📋", "normal", "Read task list"),
    "MODIFY_AUDIO_SETTINGS": ("🔊", "normal", "Modify audio settings"),
    "NFC": ("📻", "normal", "Use NFC"),
    "BLUETOOTH": ("📶", "normal", "Use Bluetooth"),
    "BLUETOOTH_ADMIN": ("📶", "normal", "Administer Bluetooth"),
    "FLASHLIGHT": ("🔦", "normal", "Flashlight"),
    "INSTALL_SHORTCUT": ("📌", "normal", "Create shortcut"),
    "UNINSTALL_SHORTCUT": ("📌", "normal", "Remove shortcut"),
    "DISABLE_KEYGUARD": ("🔓", "normal", "Disable keyguard"),
    "QUERY_ALL_PACKAGES": ("📦", "normal", "Read installed app list"),
    "BROADCAST_STICKY": ("📻", "normal", "Sticky broadcast"),
    "SET_TIME_ZONE": ("⏰", "normal", "Set time zone"),
    "SET_ALARM": ("⏰", "normal", "Set alarm"),
    "WRITE_SYNC_SETTINGS": ("⚙️", "normal", "Write sync settings"),
    "READ_SYNC_SETTINGS": ("⚙️", "normal", "Read sync settings"),
    "READ_SYNC_STATS": ("⚙️", "normal", "Read sync stats"),
    "USE_FULL_SCREEN_INTENT": ("📺", "normal", "Full screen intent"),
    "BROADCAST_SMS": ("📨", "normal", "Broadcast SMS"),
    "RECEIVE_EMERGENCY_BROADCAST": ("🚨", "normal", "Emergency broadcast"),

    # ============ NORMAL: GOOGLE / VENDOR ============
    "AD_ID": ("🎯", "normal", "Advertising ID (Google Ads)"),
    "ACCESS_ADSERVICES_AD_ID": ("🎯", "normal", "Ads Services: Ad ID"),
    "ACCESS_ADSERVICES_ATTRIBUTION": ("🎯", "normal", "Ads Services: Attribution"),
    "ACCESS_ADSERVICES_CUSTOM_AUDIENCE": ("🎯", "normal", "Ads: Custom Audience"),
    "ACCESS_ADSERVICES_TOPICS": ("🎯", "normal", "Ads Services: Topics"),
    "BIND_GET_INSTALL_REFERRER_SERVICE": ("🔗", "normal", "Read install referrer"),
    "DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION": ("📻", "normal", "Dynamic receiver"),
    "RECEIVE": ("📨", "normal", "Receive broadcast (C2DM)"),
    "C2D_MESSAGE": ("📨", "normal", "Cloud to Device Message"),
    "WRITE_INTERNAL_STORAGE": ("📁", "normal", "Write internal storage"),
    "READ_INTERNAL_STORAGE": ("📁", "normal", "Read internal storage"),
    "ATTEST": ("🔒", "normal", "Attest (safety net)"),

    # ============ SIGNATURE ============
    "BILLING": ("💳", "signature", "In-app purchases (IAP)"),
    "CHECK_LICENSE": ("🔑", "signature", "Check Google Play license"),
    "INSTALL_PACKAGES": ("📦", "signature", "Install APK (system app)"),
    "DELETE_PACKAGES": ("🗑️", "signature", "Uninstall APK (system app)"),
    "WRITE_SECURE_SETTINGS": ("🔒", "signature", "Modify secure settings"),
    "DUMP": ("💾", "signature", "Dump system state"),
    "READ_LOGS": ("📜", "signature", "Read system logs"),
    "CAPTURE_AUDIO_OUTPUT": ("🎤", "signature", "Capture audio output"),
    "CAPTURE_VIDEO_OUTPUT": ("🎬", "signature", "Capture video output"),
    "MODIFY_AUDIO_ROUTING": ("🔊", "signature", "Modify audio routing"),
    "CHANGE_CONFIGURATION": ("⚙️", "signature", "Change configuration"),
    "DEVICE_POWER": ("🔋", "signature", "Manage device power"),
    "REBOOT": ("🔄", "signature", "Reboot"),
    "SHUTDOWN": ("⏻", "signature", "Shut down"),
    "MASTER_CLEAR": ("💥", "signature", "Wipe data"),
    "MOUNT_FORMAT_FILESYSTEMS": ("💾", "signature", "Format filesystem"),
    "MOUNT_UNMOUNT_FILESYSTEMS": ("💾", "signature", "Mount/unmount FS"),
    "SET_PREFERRED_APPLICATIONS": ("🎯", "signature", "Set preferred apps"),
    "FORCE_BACK": ("⬅️", "signature", "Force back"),
    "MANAGE_APP_TOKENS": ("🎫", "signature", "Manage app tokens"),
    "ACCOUNT_MANAGER": ("👤", "signature", "Account manager"),
    "WRITE_APN_SETTINGS": ("📶", "signature", "Modify APN settings"),
    "MANAGE_USB": ("🔌", "signature", "Manage USB"),
    "MANAGE_USERS": ("👥", "signature", "Manage users"),
    "INTERACT_ACROSS_USERS": ("👥", "signature", "Cross-user interaction"),
}


# ============================================================
# ROBUST CLASSIFIER
# ============================================================
def _classify(perm: str) -> tuple[str, str, str]:
    """
    Return (emoji, category, description).
    Handles full name + short name + progressive suffix.
    """
    # 1. Exact full-name match
    if perm in _PERMISSION_DB:
        return _PERMISSION_DB[perm]

    # 2. Short name (last segment)
    short = perm.rsplit(".", 1)[-1]
    if short in _PERMISSION_DB:
        return _PERMISSION_DB[short]

    # 3. Progressive suffixes
    parts = perm.split(".")
    for i in range(1, len(parts)):
        suffix = ".".join(parts[i:])
        if suffix in _PERMISSION_DB:
            return _PERMISSION_DB[suffix]

    # 4. Fallback heuristic
    if ".permission." in perm:
        return ("❔", "normal", f"Android permission: {short}")
    if perm.startswith("com.") or perm.startswith("net."):
        return ("❔", "normal", f"Vendor permission: {short}")

    return ("❔", "other", t("permission_picker.no_desc"))


_CATEGORY_ORDER = (
    "dangerous", "special", "normal", "signature", "other",
)

_CATEGORY_KEYS = {
    "dangerous": "permission_picker.cat.dangerous",
    "special": "permission_picker.cat.special",
    "normal": "permission_picker.cat.normal",
    "signature": "permission_picker.cat.signature",
    "other": "permission_picker.cat.other",
}

_CATEGORY_EMOJI = {
    "dangerous": "🔴",
    "special": "🟠",
    "normal": "🟢",
    "signature": "⚙️",
    "other": "❔",
}


def _category_label(cat: str) -> str:
    return t(_CATEGORY_KEYS.get(cat, _CATEGORY_KEYS["other"]))


# ============================================================
# DIALOG
# ============================================================
class PermissionPickerDialog(QDialog):
    """Dialog chọn permission để XÓA khỏi AndroidManifest.xml."""

    def __init__(
        self,
        apk_path: str,
        package: str = "",
        app_name: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.apk_path = apk_path
        self.package = package
        self.app_name = app_name
        self.item_map: dict[str, QTreeWidgetItem] = {}
        self.summary: QLabel | None = None
        self.warn_label: QLabel | None = None

        self.setWindowTitle(
            t(
                "permission_picker.title",
                name=app_name or package,
            )
        )

        from PyQt6.QtWidgets import QApplication
        screen = QApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            self.resize(
                min(760, int(avail.width() * 0.55)),
                min(760, int(avail.height() * 0.9)),
            )
            self.setMinimumSize(560, 500)

        self.permissions = self._load_permissions()

        # Debug classification (nếu bật LP_PERM_DEBUG)
        if os.environ.get("LP_PERM_DEBUG", "").strip():
            self._debug_log()

        self._init_ui()

    # ============================================================
    # LOAD + DEBUG
    # ============================================================
    def _load_permissions(self) -> list[str]:
        try:
            apk = APK(self.apk_path)
            perms = list(apk.get_permissions() or [])
            return sorted(set(perms))
        except Exception as e:
            logger.warning("Failed to read permissions: %s", e)
            return []

    def _debug_log(self) -> None:
        counts = {
            "dangerous": 0, "special": 0, "normal": 0,
            "signature": 0, "other": 0,
        }
        logger.info(
            "Permission classification (%d perms):",
            len(self.permissions),
        )
        for perm in self.permissions:
            emoji, cat, _ = _classify(perm)
            counts[cat] = counts.get(cat, 0) + 1
            logger.info("  [%-9s] %s", cat, perm)
        logger.info("Category counts: %s", counts)

    # ============================================================
    # UI
    # ============================================================
    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        # Header
        header = QLabel(
            f"<b style='font-size:14px;'>"
            f"📋 {self.app_name or self.package or 'APK'}</b>"
        )
        layout.addWidget(header)

        sub = QLabel(
            t(
                "permission_picker.found",
                count=len(self.permissions),
            )
        )
        sub.setWordWrap(True)
        layout.addWidget(sub)

        # Preset buttons
        preset_row = QHBoxLayout()
        for label_key, slot in [
            ("permission_picker.preset_dangerous", self._preset_dangerous),
            ("permission_picker.preset_safe", self._preset_safe),
            ("permission_picker.preset_all", self._preset_all),
            ("permission_picker.preset_none", self._preset_none),
        ]:
            btn = QPushButton(t(label_key))
            btn.clicked.connect(slot)
            preset_row.addWidget(btn)
        layout.addLayout(preset_row)

        # Tree
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([
            t("permission_picker.col_permission"),
            t("permission_picker.col_desc"),
        ])
        self.tree.setColumnWidth(0, 340)
        self.tree.setIndentation(16)
        self.tree.setAnimated(True)
        self.tree.itemChanged.connect(self._on_item_changed)
        # Custom checkbox indicator
        self.tree.setStyleSheet("""
            QTreeWidget::indicator {
                width: 16px;
                height: 16px;
                border: 1px solid #30363d;
                border-radius: 3px;
                background-color: #0d1117;
            }
            QTreeWidget::indicator:checked {
                background-color: #238636;
                border-color: #2ea043;
            }
            QTreeWidget::indicator:unchecked:hover {
                border-color: #58a6ff;
            }
        """)

        # Warning banner
        self.warn_label = QLabel("")
        self.warn_label.setStyleSheet(
            "background-color:#3d1c1c; border:1px solid #f85149;"
            "border-radius:6px; color:#f0f6fc; padding:8px;"
            "font-size:11px;"
        )
        self.warn_label.setWordWrap(True)
        self.warn_label.setVisible(False)

        # === SELECTED LIST PANEL ===
        self.selected_panel = QFrame()
        self.selected_panel.setStyleSheet(
            "QFrame { background-color: #0d1117; "
            "border: 1px solid #30363d; border-radius: 6px; }"
        )
        sel_layout = QVBoxLayout(self.selected_panel)
        sel_layout.setContentsMargins(10, 8, 10, 8)
        sel_layout.setSpacing(4)

        sel_header = QLabel(
            f"<b style='color:#f0f6fc; font-size:11px;'>"
            f"{t('permission_picker.selected_header')}</b>"
        )
        sel_layout.addWidget(sel_header)

        self.selected_text = QLabel(
            t("permission_picker.selected_empty")
        )
        self.selected_text.setStyleSheet(
            "color:#8b949e; font-size:11px;"
            "font-family: 'Cascadia Code', Consolas, monospace;"
        )
        self.selected_text.setWordWrap(True)
        self.selected_text.setMinimumHeight(50)
        sel_layout.addWidget(self.selected_text)

        # Summary
        self.summary = QLabel(
            t("permission_picker.summary", count=0)
        )
        self.summary.setStyleSheet(
            "color:#58a6ff; font-size:11px; font-weight:bold;"
        )

        # Build tree
        self._build_tree()
        layout.addWidget(self.tree, 2)
        layout.addWidget(self.selected_panel, 0)
        layout.addWidget(self.warn_label)
        layout.addWidget(self.summary)

        # Buttons
        btns = QHBoxLayout()
        btns.addStretch()
        cancel = QPushButton(t("dialog.common.cancel"))
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)

        apply_btn = QPushButton(t("permission_picker.btn_apply"))
        apply_btn.setStyleSheet(
            "background-color:#da3633; color:white;"
            "font-weight:bold; padding:8px 20px; border-radius:6px;"
        )
        apply_btn.clicked.connect(self._on_apply)
        btns.addWidget(apply_btn)
        layout.addLayout(btns)

    # ============================================================
    # TREE BUILD
    # ============================================================
    def _build_tree(self) -> None:
        self.tree.blockSignals(True)

        by_cat: dict[str, list[tuple[str, str, str, str]]] = {}
        for perm in self.permissions:
            emoji, cat, desc = _classify(perm)
            short = perm.rsplit(".", 1)[-1]
            by_cat.setdefault(cat, []).append((perm, short, emoji, desc))

        for cat in _CATEGORY_ORDER:
            items = by_cat.get(cat, [])
            if not items:
                continue

            grp = QTreeWidgetItem(
                self.tree,
                [_category_label(cat), f"({len(items)})"],
            )
            grp.setExpanded(cat in ("dangerous", "special"))
            font = grp.font(0)
            font.setBold(True)
            grp.setFont(0, font)

            for perm, short, emoji, desc in items:
                item = QTreeWidgetItem(
                    grp, [f"{emoji}  {short}", desc]
                )
                item.setFlags(
                    item.flags() | Qt.ItemFlag.ItemIsUserCheckable
                )
                item.setCheckState(0, Qt.CheckState.Unchecked)
                item.setToolTip(0, perm)
                self.item_map[perm] = item

        self.tree.blockSignals(False)
        self._update_summary()

    # ============================================================
    # SUMMARY + WARNINGS
    # ============================================================
    def _update_summary(self) -> None:
        if self.summary is None:
            return
        selected = self.get_selected_permissions()
        n = len(selected)
        self.summary.setText(
            t("permission_picker.summary", count=n)
        )

        # Update selected panel
        if hasattr(self, "selected_text"):
            if not selected:
                self.selected_text.setText(
                    t("permission_picker.selected_empty")
                )
                self.selected_text.setStyleSheet(
                    "color:#8b949e; font-size:11px;"
                    "font-family: 'Cascadia Code', Consolas, monospace;"
                )
            else:
                lines = []
                for perm in selected:
                    _, cat, _ = _classify(perm)
                    emoji = _CATEGORY_EMOJI.get(cat, "•")
                    short = perm.rsplit(".", 1)[-1]
                    lines.append(f"{emoji} {short}")
                self.selected_text.setText("\n".join(lines))
                self.selected_text.setStyleSheet(
                    "color:#f0f6fc; font-size:11px;"
                    "font-family: 'Cascadia Code', Consolas, monospace;"
                )

    def _check_warnings(self) -> None:
        if self.warn_label is None:
            return
        selected = self.get_selected_permissions()
        warns = []
        for perm in selected:
            short = perm.rsplit(".", 1)[-1]
            if short == "INTERNET":
                warns.append(t("permission_picker.warn_internet"))
            elif short == "BILLING":
                warns.append(t("permission_picker.warn_billing"))
        if warns:
            self.warn_label.setText("\n".join(warns))
            self.warn_label.setVisible(True)
        else:
            self.warn_label.setVisible(False)

    # ============================================================
    # SELECTION
    # ============================================================
    def _iter_categories(self) -> dict[str, list[str]]:
        by_cat: dict[str, list[str]] = {}
        for perm in self.permissions:
            _, cat, _ = _classify(perm)
            by_cat.setdefault(cat, []).append(perm)
        return by_cat

    def _preset_dangerous(self) -> None:
        by_cat = self._iter_categories()
        for perm in by_cat.get("dangerous", []):
            self.item_map[perm].setCheckState(
                0, Qt.CheckState.Checked
            )

    def _preset_safe(self) -> None:
        by_cat = self._iter_categories()
        safe = (
            by_cat.get("normal", [])
            + by_cat.get("signature", [])
        )
        for perm in safe:
            self.item_map[perm].setCheckState(
                0, Qt.CheckState.Checked
            )

    def _preset_all(self) -> None:
        for item in self.item_map.values():
            item.setCheckState(0, Qt.CheckState.Checked)

    def _preset_none(self) -> None:
        for item in self.item_map.values():
            item.setCheckState(0, Qt.CheckState.Unchecked)

    def _on_item_changed(self, _item, _col) -> None:
        self._update_summary()
        self._check_warnings()

    # ============================================================
    # PUBLIC
    # ============================================================
    def get_selected_permissions(self) -> list[str]:
        return [
            perm for perm, item in self.item_map.items()
            if item.checkState(0) == Qt.CheckState.Checked
        ]

    # ============================================================
    # APPLY — with detailed confirmation
    # ============================================================
    def _on_apply(self) -> None:
        selected = self.get_selected_permissions()
        if not selected:
            QMessageBox.information(
                self, t("permission_picker.no_selection_title"),
                t("permission_picker.no_selection_msg"),
            )
            return

        # Build detailed confirmation
        dangerous_selected = []
        lines = []
        for perm in selected:
            _, cat, _ = _classify(perm)
            short = perm.rsplit(".", 1)[-1]
            emoji = _CATEGORY_EMOJI.get(cat, "•")
            lines.append(f"  {emoji}  {short}")
            if short in ("INTERNET", "ACCESS_NETWORK_STATE"):
                dangerous_selected.append(short)

        msg_text = t(
            "permission_picker.confirm_body",
            count=len(selected),
            list="<br>".join(lines),
        )

        if dangerous_selected:
            msg_text += t(
                "permission_picker.confirm_warning",
                perms=", ".join(dangerous_selected),
            )

        reply = QMessageBox.question(
            self, t("permission_picker.confirm_title"),
            msg_text,
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        self.accept()
