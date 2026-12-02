"""
Ký APK với AOSP platform/media/shared keys.

Ưu tiên apksigner (Android SDK build-tools) — hỗ trợ v1+v2+v3+v4.
Fallback uber-apk-signer (v1+v2+v3) nếu không có apksigner.
Fallback cuối: jarsigner (v1 only) nếu không có cả hai.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)


class APKSigner:
    KEY_ALIASES = {
        "platform": "platform",
        "media": "media",
        "shared": "shared",
        "testkey": "testkey",
    }

    def __init__(self, tools_dir: str, log_callback=print):
        self.tools_dir = tools_dir
        self.keys_dir = os.path.join(tools_dir, "keys")
        self.log = log_callback
        self._apksigner = self._find_apksigner()

    # ---------------- FIND APKSIGNER ----------------
    def _find_apksigner(self) -> str | None:
        """Tìm apksigner (PATH > ANDROID_HOME/build-tools/<ver>)."""
        exe = shutil.which("apksigner") or shutil.which("apksigner.bat")
        if exe:
            return exe

        sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
        if not sdk:
            return None

        build_tools = os.path.join(sdk, "build-tools")
        if not os.path.isdir(build_tools):
            return None

        exe_name = "apksigner.bat" if os.name == "nt" else "apksigner"
        versions = sorted(os.listdir(build_tools), reverse=True)
        for v in versions:
            candidate = os.path.join(build_tools, v, exe_name)
            if os.path.exists(candidate):
                return candidate
        return None

    # ---------------- PUBLIC API ----------------
    def sign_apk(
        self,
        apk_path: str,
        key_type: str = "platform",
        log_callback=None,
    ) -> str:
        log = log_callback or self.log

        if key_type not in self.KEY_ALIASES:
            raise ValueError(f"Unsupported key type: {key_type}")

        if not os.path.exists(apk_path):
            raise FileNotFoundError(apk_path)

        pk8 = os.path.join(self.keys_dir, f"{key_type}.pk8")
        pem = os.path.join(self.keys_dir, f"{key_type}.x509.pem")

        if not (os.path.exists(pk8) and os.path.exists(pem)):
            raise FileNotFoundError(f"Missing key files: {pk8} / {pem}")

        # Convert pk8+pem → p12
        p12 = self._pk8_to_p12(pk8, pem, key_type, log)

        # Try apksigner first (v1+v2+v3+v4)
        if self._apksigner:
            log(f"[*] [Signer] Using apksigner: {self._apksigner}")
            try:
                return self._sign_with_apksigner(
                    apk_path, p12, key_type, log
                )
            except Exception as e:
                log(f"[!] [Signer] apksigner fail: {e} — fallback jarsigner")
        else:
            log(
                "[!] [Signer] apksigner not found — falling back to jarsigner "
                "(v1 only, may fail on Android 11+)"
            )

        # Fallback jarsigner
        uber = self._find_uber_signer()
        if uber:
            try:
                return self._sign_with_uber(
                    uber, apk_path, p12, key_type, log
                )
            except Exception as e:
                log(
                    f"[!] [Signer] uber-apk-signer fail: {e} — "
                    "fallback jarsigner"
                )

        jks = self._p12_to_jks(p12, key_type, log)
        return self._jarsigner(apk_path, jks, key_type, log)

    # ---------------- APKSIGNER PATH ----------------
    def _sign_with_apksigner(
        self, apk_path: str, p12: str, alias: str, log
    ) -> str:
        signed = apk_path.replace(".apk", "_signed.apk")
        apksigner = self._apksigner
        if apksigner is None:
            raise RuntimeError("apksigner not available")
        cmd = [
            apksigner,
            "sign",
            "--ks", p12,
            "--ks-type", "PKCS12",
            "--ks-pass", "pass:android",
            "--ks-key-alias", alias,
            "--key-pass", "pass:android",
            "--v1-signing-enabled", "true",
            "--v2-signing-enabled", "true",
            "--v3-signing-enabled", "true",
            "--out", signed,
            apk_path,
        ]
        log("[*] [Signer] apksigner sign --ks-type PKCS12 ...")
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(
                f"apksigner failed: {proc.stderr or proc.stdout}"
            )
        log("[✔] [Signer] Signed with apksigner (v1+v2+v3)")
        return signed

    # ---------------- UBER-APK-SIGNER (custom key) ----------------
    def _find_uber_signer(self) -> str | None:
        for candidate in (
            os.path.join(self.tools_dir, "bin", "uber-apk-signer.jar"),
            os.path.join(self.tools_dir, "uber-apk-signer.jar"),
        ):
            if os.path.exists(candidate):
                return candidate
        return None

    def _sign_with_uber(
        self, uber: str, apk_path: str, p12: str, alias: str, log,
    ) -> str:
        out_dir = tempfile.mkdtemp(prefix="sign_")
        cmd = [
            "java", "-jar", uber,
            "--apks", apk_path,
            "--ks", p12,
            "--ksAlias", alias,
            "--ksPass", "android",
            "--ksKeyPass", "android",
            "--allowResign",
            "-o", out_dir,
        ]
        log("[*] [Signer] uber-apk-signer (custom key)...")
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(
                f"uber-apk-signer failed: {proc.stderr or proc.stdout}"
            )
        candidates = sorted(
            Path(out_dir).glob("*.apk"),
            key=lambda path: path.stat().st_mtime,
        )
        if not candidates:
            raise RuntimeError("uber-apk-signer produced no APK")
        signed = str(candidates[-1])
        log("[✔] [Signer] Signed with uber-apk-signer (v1+v2+v3)")
        return signed

    # ---------------- JARSIGNER FALLBACK ----------------
    def _jarsigner(self, apk: str, keystore: str, alias: str, log) -> str:
        signed = apk.replace(".apk", "_signed.apk")
        cmd = [
            "jarsigner",
            "-keystore", keystore,
            "-storepass", "android",
            "-keypass", "android",
            "-sigalg", "SHA256withRSA",
            "-digestalg", "SHA-256",
            "-signedjar", signed,
            apk,
            alias,
        ]
        self._run(cmd, log, "jarsigner")
        return signed

    # ---------------- CONVERSION ----------------
    def _pk8_to_p12(
        self, pk8: str, pem: str, alias: str, log
    ) -> str:
        """Convert pk8+pem → PKCS12 (apksigner accepts directly).

        AOSP ``.pk8`` files are DER-encoded PKCS#8, so convert to PEM first.
        """
        tmp = tempfile.mkdtemp(prefix="sign_")
        key_pem = os.path.join(tmp, "key.pem")
        p12 = os.path.join(tmp, "key.p12")

        convert = [
            "openssl", "pkey",
            "-in", pk8,
            "-inform", "DER",
            "-out", key_pem,
        ]
        self._run(convert, log, "openssl pkey (DER->PEM)")

        cmd = [
            "openssl", "pkcs12", "-export",
            "-in", pem,
            "-inkey", key_pem,
            "-out", p12,
            "-name", alias,
            "-passout", "pass:android",
        ]
        self._run(cmd, log, "openssl pkcs12")
        return p12

    def _p12_to_jks(self, p12: str, alias: str, log) -> str:
        """Convert p12 → JKS (cho jarsigner fallback)."""
        tmp = os.path.dirname(p12)
        jks = os.path.join(tmp, f"{alias}.jks")

        cmd = [
            "keytool", "-importkeystore",
            "-destkeystore", jks,
            "-deststorepass", "android",
            "-srckeystore", p12,
            "-srcstoretype", "PKCS12",
            "-srcstorepass", "android",
            "-alias", alias,
        ]
        self._run(cmd, log, "keytool import")
        return jks

    # ---------------- RUN HELPER ----------------
    def _run(self, cmd: list[str], log, label: str) -> None:
        if shutil.which(cmd[0]) is None:
            raise RuntimeError(f"Command not found: {cmd[0]}")
        log(f"[*] [Signer] {label}...")
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"{label} failed: {proc.stderr}")
