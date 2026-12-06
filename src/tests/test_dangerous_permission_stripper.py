"""Test DangerousPermissionStripper — curated dangerous set removal."""
from __future__ import annotations

import os

from patcher.permission_changer import DangerousPermissionStripper


def _write_manifest(tmp: str, perms: list[str]) -> str:
    lines = ['<?xml version="1.0" encoding="utf-8"?>', "<manifest>"]
    for p in perms:
        lines.append(f'    <uses-permission android:name="{p}"/>')
    lines.append("</manifest>")
    path = os.path.join(tmp, "AndroidManifest.xml")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def test_curated_floor_removed(tmp_path, monkeypatch):
    monkeypatch.delenv("LP_STRIP_DANGEROUS_PERMS", raising=False)
    tmp = str(tmp_path)
    _write_manifest(tmp, [
        "android.permission.INTERNET",
        "android.permission.READ_SMS",
        "android.permission.CAMERA",
        "android.permission.ACCESS_FINE_LOCATION",
    ])
    p = DangerousPermissionStripper(tmp, log_callback=lambda *_: None)
    assert p.patch() == 1
    with open(os.path.join(tmp, "AndroidManifest.xml"), encoding="utf-8") as f:
        out = f.read()
    assert "INTERNET" in out  # not dangerous -> kept
    assert "READ_SMS" not in out
    assert "CAMERA" not in out
    assert "ACCESS_FINE_LOCATION" not in out


def test_env_adds_without_dropping_floor(tmp_path, monkeypatch):
    monkeypatch.setenv(
        "LP_STRIP_DANGEROUS_PERMS", "android.permission.INTERNET"
    )
    tmp = str(tmp_path)
    _write_manifest(tmp, [
        "android.permission.INTERNET",
        "android.permission.SEND_SMS",
    ])
    p = DangerousPermissionStripper(tmp, log_callback=lambda *_: None)
    # Floor still present alongside the env addition.
    assert "android.permission.SEND_SMS" in p.permissions_to_remove
    assert "android.permission.INTERNET" in p.permissions_to_remove
    assert p.patch() == 1
    with open(os.path.join(tmp, "AndroidManifest.xml"), encoding="utf-8") as f:
        out = f.read()
    assert "SEND_SMS" not in out
    assert "INTERNET" not in out


def test_idempotent(tmp_path, monkeypatch):
    monkeypatch.delenv("LP_STRIP_DANGEROUS_PERMS", raising=False)
    tmp = str(tmp_path)
    _write_manifest(tmp, ["android.permission.READ_SMS"])
    p = DangerousPermissionStripper(tmp, log_callback=lambda *_: None)
    assert p.patch() == 1
    assert p.patch() == 0


def test_no_manifest_no_crash(tmp_path):
    p = DangerousPermissionStripper(str(tmp_path), log_callback=lambda *_: None)
    assert p.patch() == 0
