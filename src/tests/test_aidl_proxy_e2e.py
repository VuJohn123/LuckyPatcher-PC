"""End-to-end test for the AIDL proxy pipeline wiring.

Regression: ``main._generate_aidl_proxy_if_needed`` generated a BillingService
proxy package but the dir was orphaned — never passed to the patcher — so the
``aidl_proxy`` mode either crashed (missing ``proxy_source_dir``) or injected
nothing. These tests prove the generated proxy is actually injected via
``process_mode`` after ``set_aidl_proxy_dir`` registers the smali subdir.
"""
from __future__ import annotations

import os

from core import pipeline_executor as pe
from patcher.aidl_proxy_generator import generate_aidl_proxy


def _make_decompiled(tmp_path):
    decomp = tmp_path / "decompiled"
    smali = decomp / "smali"
    smali.mkdir(parents=True)
    (decomp / "AndroidManifest.xml").write_text(
        "<manifest><application></application></manifest>",
        encoding="utf-8",
    )
    return decomp


def test_generated_proxy_is_injected_end_to_end(tmp_path):
    try:
        # 1. Generate the proxy package (as main.py does).
        proxy_dir = str(tmp_path / "aidl_proxy" / "app")
        result = generate_aidl_proxy(proxy_dir, log_callback=lambda *_: None)
        assert result.is_valid
        smali_src = os.path.join(proxy_dir, "smali")
        assert os.path.isdir(smali_src)

        # 2. Register the smali subdir (as main.py does).
        pe.set_aidl_proxy_dir(smali_src)

        # 3. Run the real mode through the executor.
        decomp = _make_decompiled(tmp_path)
        pe.process_mode(
            "aidl_proxy", str(decomp), [], str(tmp_path / "x.apk"),
            lambda *_: None,
        )

        # 4. Proxy smali copied under decompiled/smali (no double-nesting).
        billing = (
            decomp / "smali" / "com" / "chelpus" / "lackypatch"
            / "BillingService.smali"
        )
        assert billing.exists(), "BillingService.smali not injected"
        assert not (decomp / "smali" / "smali").exists(), "double-nested smali"

        # 5. Manifest got the proxy service exactly once.
        manifest = (decomp / "AndroidManifest.xml").read_text(
            encoding="utf-8"
        )
        assert manifest.count("IInAppBillingServiceProxy") == 1
    finally:
        pe.set_aidl_proxy_dir(None)


def test_aidl_proxy_idempotent(tmp_path):
    try:
        proxy_dir = str(tmp_path / "aidl_proxy" / "app")
        generate_aidl_proxy(proxy_dir, log_callback=lambda *_: None)
        pe.set_aidl_proxy_dir(os.path.join(proxy_dir, "smali"))

        decomp = _make_decompiled(tmp_path)
        for _ in range(2):
            pe.process_mode(
                "aidl_proxy", str(decomp), [], str(tmp_path / "x.apk"),
                lambda *_: None,
            )

        manifest = (decomp / "AndroidManifest.xml").read_text(
            encoding="utf-8"
        )
        # Injected once, not duplicated on the second run.
        assert manifest.count("IInAppBillingServiceProxy") == 1
    finally:
        pe.set_aidl_proxy_dir(None)


def test_aidl_proxy_without_source_is_graceful(tmp_path):
    """No registered dir → the mode runs without raising (the manifest service
    injection is unconditional by design; only the smali copy needs a source).
    """
    try:
        pe.set_aidl_proxy_dir(None)
        decomp = _make_decompiled(tmp_path)
        result = pe.process_mode(
            "aidl_proxy", str(decomp), [], str(tmp_path / "x.apk"),
            lambda *_: None,
        )
        # No crash; a result dict is returned.
        assert isinstance(result, dict)
        # No proxy smali was copied (no source registered).
        assert not (
            decomp / "smali" / "com" / "chelpus" / "lackypatch"
        ).exists()
    finally:
        pe.set_aidl_proxy_dir(None)
