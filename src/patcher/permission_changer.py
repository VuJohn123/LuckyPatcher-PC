"""Thay đổi permissions trong AndroidManifest.xml.

v2 (2026):
  - Hỗ trợ env var `LP_PERMS_TO_REMOVE` — UI picker truyền list
    permission qua env, không cần modify constructor call trong
    pipeline_executor.
  - Priority: explicit arg > env var > DEFAULT_REMOVE.
"""
from __future__ import annotations

import logging
import os
import re

from patcher.base import BasePatcher

logger = logging.getLogger(__name__)


class PermissionChanger(BasePatcher):
    # Fallback khi không có arg và không có env var
    DEFAULT_REMOVE: tuple[str, ...] = (
        "android.permission.READ_SMS",
        "android.permission.SEND_SMS",
        "android.permission.RECEIVE_SMS",
        "android.permission.READ_CONTACTS",
    )

    def __init__(
        self,
        decompiled_path: str,
        permissions_to_remove=None,
        log_callback=print,
        file_cache=None,
    ):
        super().__init__(decompiled_path, log_callback, file_cache)
        self.manifest_path = os.path.join(
            decompiled_path, "AndroidManifest.xml"
        )
        self.permissions_to_remove = self._resolve_permissions(
            permissions_to_remove
        )

    def _resolve_permissions(self, explicit: list | None) -> list[str]:
        """
        Priority:
          1. explicit (từ code, test)
          2. env var `LP_PERMS_TO_REMOVE` (từ UI picker)
          3. DEFAULT_REMOVE
        """
        if explicit:
            return list(explicit)

        env_val = os.environ.get("LP_PERMS_TO_REMOVE", "").strip()
        if env_val:
            perms = [p.strip() for p in env_val.split(",") if p.strip()]
            if perms:
                logger.debug(
                    "PermissionChanger: using %d perms from env var",
                    len(perms),
                )
                return perms

        return list(self.DEFAULT_REMOVE)

    # ============================================================
    # PATCH
    # ============================================================
    def remove_permissions(self) -> bool:
        try:
            content = self._read(self.manifest_path)
        except OSError:
            return False

        original = content
        removed = 0
        for perm in self.permissions_to_remove:
            pat = (
                r'<uses-permission\s+android:name="'
                + re.escape(perm) + r'"\s*/?>\s*\n?'
            )
            new_content, count = re.subn(
                pat, "", content, flags=re.IGNORECASE,
            )
            if count > 0:
                content = new_content
                removed += count

        if content != original:
            self._write(self.manifest_path, content)
            self.log(
                f"[✔] [PermissionChanger] Removed {removed} permission(s)"
            )
            return True
        return False

    def patch(self) -> int:
        return 1 if self.remove_permissions() else 0


# Curated dangerous-permission floor for the one-shot stripper. These are the
# runtime/per-user-data permissions that most often gate privacy-sensitive
# features; removing them is a hardening / de-feature action.
_DANGEROUS_PERMISSIONS: tuple[str, ...] = (
    # Messaging / calls
    "android.permission.READ_SMS",
    "android.permission.SEND_SMS",
    "android.permission.RECEIVE_SMS",
    "android.permission.READ_CALL_LOG",
    "android.permission.WRITE_CALL_LOG",
    "android.permission.CALL_PHONE",
    "android.permission.READ_PHONE_STATE",
    "android.permission.READ_PHONE_NUMBERS",
    "android.permission.PROCESS_OUTGOING_CALLS",
    "android.permission.ANSWER_PHONE_CALLS",
    # Contacts
    "android.permission.READ_CONTACTS",
    "android.permission.WRITE_CONTACTS",
    "android.permission.GET_ACCOUNTS",
    # Location
    "android.permission.ACCESS_FINE_LOCATION",
    "android.permission.ACCESS_COARSE_LOCATION",
    "android.permission.ACCESS_BACKGROUND_LOCATION",
    # Sensors / capture
    "android.permission.CAMERA",
    "android.permission.RECORD_AUDIO",
    "android.permission.BODY_SENSORS",
    "android.permission.ACTIVITY_RECOGNITION",
    # Calendar
    "android.permission.READ_CALENDAR",
    "android.permission.WRITE_CALENDAR",
    # Storage (legacy broad access)
    "android.permission.READ_EXTERNAL_STORAGE",
    "android.permission.WRITE_EXTERNAL_STORAGE",
)


class DangerousPermissionStripper(PermissionChanger):
    """One-shot removal of a curated dangerous-permission set.

    The curated set is always the floor; the ``LP_STRIP_DANGEROUS_PERMS`` env
    var (comma-separated) *adds* extra permissions without dropping the floor.
    """

    DEFAULT_REMOVE: tuple[str, ...] = _DANGEROUS_PERMISSIONS

    def _resolve_permissions(self, explicit: list | None) -> list[str]:
        # Start from the curated floor (explicit arg still wins for tests).
        base = list(explicit) if explicit else list(_DANGEROUS_PERMISSIONS)

        env_val = os.environ.get("LP_STRIP_DANGEROUS_PERMS", "").strip()
        if env_val:
            extra = [p.strip() for p in env_val.split(",") if p.strip()]
            for perm in extra:
                if perm not in base:
                    base.append(perm)

        return base

    def remove_permissions(self) -> bool:
        try:
            content = self._read(self.manifest_path)
        except OSError:
            return False

        original = content
        removed = 0
        for perm in self.permissions_to_remove:
            pat = (
                r'<uses-permission\s+android:name="'
                + re.escape(perm) + r'"\s*/?>\s*\n?'
            )
            new_content, count = re.subn(
                pat, "", content, flags=re.IGNORECASE,
            )
            if count > 0:
                content = new_content
                removed += count

        if content != original:
            self._write(self.manifest_path, content)
            self.log(
                f"[✔] [DangerousPermStripper] Removed {removed} "
                "permission(s)"
            )
            return True
        return False
