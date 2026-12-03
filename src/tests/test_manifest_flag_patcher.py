"""Test manifest flag patchers — debuggable / backup / cleartext."""
import os
import tempfile

from patcher.manifest_flag_patcher import (
    BackupEnablePatcher,
    CleartextPatcher,
    DebugDebuggablePatcher,
)

_MANIFEST = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<manifest xmlns:android="http://schemas.android.com/apk/res/android">\n'
    '    <application android:label="App" android:theme="@style/T">\n'
    '        <activity android:name=".Main"/>\n'
    '    </application>\n'
    '</manifest>\n'
)


def _run(tmp: str, cls, manifest: str = _MANIFEST):
    p = os.path.join(tmp, "AndroidManifest.xml")
    with open(p, "w", encoding="utf-8") as f:
        f.write(manifest)
    n = cls(tmp, log_callback=lambda *_: None).patch()
    with open(p, encoding="utf-8") as f:
        return n, f.read()


def test_debuggable_set():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _run(tmp, DebugDebuggablePatcher)
        assert n == 1
        assert 'android:debuggable="true"' in content


def test_debuggable_idempotent():
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(tmp, "AndroidManifest.xml")
        with open(p, "w", encoding="utf-8") as f:
            f.write(_MANIFEST)
        patcher = DebugDebuggablePatcher(tmp, log_callback=lambda *_: None)
        assert patcher.patch() == 1
        # second run on the same (already patched) file changes nothing
        assert patcher.patch() == 0


def test_backup_sets_flags():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _run(tmp, BackupEnablePatcher)
        assert n == 1
        assert 'android:allowBackup="true"' in content
        assert 'android:fullBackupContent="true"' in content


def test_cleartext_sets_and_removes_config():
    with tempfile.TemporaryDirectory() as tmp:
        manifest = _MANIFEST.replace(
            'android:theme="@style/T"',
            'android:theme="@style/T" '
            'android:networkSecurityConfig="@xml/nsc"',
        )
        n, content = _run(tmp, CleartextPatcher, manifest)
        assert n == 1
        assert 'android:usesCleartextTraffic="true"' in content
        assert "networkSecurityConfig" not in content


def test_replace_existing_value():
    with tempfile.TemporaryDirectory() as tmp:
        manifest = _MANIFEST.replace(
            'android:label="App"',
            'android:label="App" android:debuggable="false"',
        )
        n, content = _run(tmp, DebugDebuggablePatcher, manifest)
        assert n == 1
        assert 'android:debuggable="true"' in content
        assert 'android:debuggable="false"' not in content


def test_no_application_untouched():
    with tempfile.TemporaryDirectory() as tmp:
        manifest = '<manifest xmlns:android="http://schemas.android.com/apk/res/android"/>\n'
        n, content = _run(tmp, DebugDebuggablePatcher, manifest)
        assert n == 0
        assert content == manifest
