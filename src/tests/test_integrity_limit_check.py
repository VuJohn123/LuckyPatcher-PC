"""Test check_integrity_limit — non-blocking server/native limit cautions."""
import os
import tempfile
import zipfile

from scanner.checks.integrity_limit_check import check_integrity_limit
from scanner.dex_index import DexIndex


def _index(classes):
    return DexIndex(
        classes=list(classes),
        classes_lower=[c.lower() for c in classes],
        method_owners={},
        method_display={},
    )


def _run(tmp, index, findings=None):
    findings = findings if findings is not None else []
    apk_path = os.path.join(tmp, "app.apk")
    check_integrity_limit(
        None, apk_path, lambda: [], findings, [], index=index,
    )
    return findings


def _types(findings):
    return {f["type"] for f in findings}


def test_play_integrity_detected():
    with tempfile.TemporaryDirectory() as tmp:
        idx = _index([
            "Lcom/google/android/play/core/integrity/IntegrityManager;",
        ])
        f = _run(tmp, idx)
        assert "limit_play_integrity" in _types(f)
        finding = next(x for x in f if x["type"] == "limit_play_integrity")
        assert finding["color"] == "orange"
        assert finding["action"] is None


def test_server_managed_license_detected():
    with tempfile.TemporaryDirectory() as tmp:
        idx = _index([
            "Lcom/google/android/vending/licensing/ServerManagedPolicy;",
        ])
        f = _run(tmp, idx)
        assert "limit_server_license" in _types(f)


def test_server_receipt_heuristic():
    with tempfile.TemporaryDirectory() as tmp:
        idx = _index(["Lcom/example/server/PurchaseVerifier;"])
        f = _run(tmp, idx)
        assert "limit_server_receipt" in _types(f)


def test_server_receipt_no_false_positive():
    with tempfile.TemporaryDirectory() as tmp:
        idx = _index(["Lcom/example/Purchase;"])
        f = _run(tmp, idx)
        assert "limit_server_receipt" not in _types(f)


def test_native_pairip_via_so():
    with tempfile.TemporaryDirectory() as tmp:
        apk_path = os.path.join(tmp, "app.apk")
        with zipfile.ZipFile(apk_path, "w") as z:
            z.writestr("lib/arm64-v8a/libpairipcore.so", b"\x7fELF")
        findings = []
        check_integrity_limit(
            None, apk_path, lambda: [], findings, [], index=_index([]),
        )
        assert "limit_native_pairip" in _types(findings)


def test_native_pairip_skipped_if_already_flagged():
    with tempfile.TemporaryDirectory() as tmp:
        apk_path = os.path.join(tmp, "app.apk")
        with zipfile.ZipFile(apk_path, "w") as z:
            z.writestr("lib/arm64-v8a/libpairipcore.so", b"\x7fELF")
        findings = [{
            "type": "license", "color": "red",
            "title": "License (PairIP packed)",
        }]
        check_integrity_limit(
            None, apk_path, lambda: [], findings, [], index=_index([]),
        )
        assert "limit_native_pairip" not in _types(findings)


def test_clean_index_no_findings():
    with tempfile.TemporaryDirectory() as tmp:
        idx = _index(["Lcom/example/MainActivity;"])
        f = _run(tmp, idx)
        assert f == []
