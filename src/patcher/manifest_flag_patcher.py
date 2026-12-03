"""
Manifest flag patcher — set / remove ``<application>`` attributes.

A single idempotent engine reused by three analysis / data-access modes:

  - ``debug_debuggable`` : ``android:debuggable="true"``
  - ``backup_enable``    : ``android:allowBackup="true"`` (+ fullBackupContent)
  - ``net_cleartext``    : ``android:usesCleartextTraffic="true"`` and drop
                           ``android:networkSecurityConfig`` (which otherwise
                           overrides the cleartext flag on API 24+)

Only the ``<application ...>`` attribute list is touched; the rest of the
manifest is byte-for-byte preserved. Idempotent: a second run changes nothing
and returns 0. These modes require decoded resources (handled by the
pipeline's ``needs_resources`` list).
"""
from __future__ import annotations

import logging
import os
import re

from patcher.base import BasePatcher

logger = logging.getLogger(__name__)

_APP_TAG_RE = re.compile(r"<application\b(?P<attrs>[^>]*)>", re.DOTALL)


class ManifestFlagPatcher(BasePatcher):
    """Set / remove attributes on the ``<application>`` element."""

    # Subclasses override these.
    SET_ATTRS: dict[str, str] = {}
    REMOVE_ATTRS: tuple[str, ...] = ()
    _LABEL: str = "ManifestFlag"

    def patch(self) -> int:
        manifest = os.path.join(self.decompiled_path, "AndroidManifest.xml")
        try:
            content = self._read(manifest)
        except OSError as e:
            self._log_traced(f"[!] [{self._LABEL}] Manifest read fail: {e}")
            return 0

        new_content = self._apply(content)
        if new_content == content:
            self._log_traced(f"[i] [{self._LABEL}] Nothing to change")
            return 0

        self._write(manifest, new_content)
        self._log_traced(f"[✔] [{self._LABEL}] Manifest updated")
        return 1

    @classmethod
    def _apply(cls, content: str) -> str:
        match = _APP_TAG_RE.search(content)
        if not match:
            return content
        attrs = match.group("attrs")
        new_attrs = attrs
        for name, value in cls.SET_ATTRS.items():
            new_attrs = cls._set_attr(new_attrs, name, value)
        for name in cls.REMOVE_ATTRS:
            new_attrs = cls._remove_attr(new_attrs, name)
        if new_attrs == attrs:
            return content
        return (
            content[: match.start("attrs")]
            + new_attrs
            + content[match.end("attrs"):]
        )

    @staticmethod
    def _set_attr(attrs: str, name: str, value: str) -> str:
        pat = re.compile(re.escape(name) + r'\s*=\s*"[^"]*"')
        if pat.search(attrs):
            return pat.sub(f'{name}="{value}"', attrs, count=1)
        return attrs.rstrip() + f' {name}="{value}"'

    @staticmethod
    def _remove_attr(attrs: str, name: str) -> str:
        pat = re.compile(r'\s*' + re.escape(name) + r'\s*=\s*"[^"]*"')
        return pat.sub("", attrs, count=1)


class DebugDebuggablePatcher(ManifestFlagPatcher):
    SET_ATTRS = {"android:debuggable": "true"}
    _LABEL = "Debuggable"


class BackupEnablePatcher(ManifestFlagPatcher):
    SET_ATTRS = {
        "android:allowBackup": "true",
        "android:fullBackupContent": "true",
    }
    _LABEL = "AllowBackup"


class CleartextPatcher(ManifestFlagPatcher):
    SET_ATTRS = {"android:usesCleartextTraffic": "true"}
    REMOVE_ATTRS = ("android:networkSecurityConfig",)
    _LABEL = "Cleartext"
