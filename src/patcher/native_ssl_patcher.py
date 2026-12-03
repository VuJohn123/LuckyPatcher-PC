"""
Native SSL unpin (RESEARCH STUB) — patch BoringSSL inside ``libssl.so``.

The Java-layer bypass (``ssl_pinning_patcher``) does not cover apps that pin in
native code (BoringSSL ``ssl_verify_peer_cert`` / ``SSL_CTX_set_verify``).
Doing this properly needs a per-ABI ``.so`` binary patcher with symbol / byte
-signature location — a separate subsystem that does not exist yet.

This mode is registered so the UI/CLI can surface it, but it is intentionally a
no-op: it logs the limitation and patches 0 files rather than shipping a
half-broken native edit. Flip ``_ENABLED`` to True once the native subsystem
lands.
"""
from __future__ import annotations

import logging
import os

from patcher.base import BasePatcher

logger = logging.getLogger(__name__)

_ENABLED = False


class NativeSSLUnpinPatcher(BasePatcher):
    """Research placeholder — never edits native libraries yet."""

    def patch(self) -> int:
        if not _ENABLED:
            self._log_traced(
                "[i] [NativeSSL] Native SSL unpin is research-only and not "
                "applied. Use the Java-layer 'net:ssl_pinning' mode instead."
            )
            return 0
            # Native .so patching is not implemented.
        libs = self._find_native_libs()
        self._log_traced(
            f"[i] [NativeSSL] Found {len(libs)} native lib(s); "
            "native patching not implemented."
        )
        return 0

    def _find_native_libs(self) -> list[str]:
        found: list[str] = []
        lib_root = os.path.join(self.decompiled_path, "lib")
        if not os.path.isdir(lib_root):
            return found
        for root, _dirs, files in os.walk(lib_root):
            for f in files:
                if f.endswith(".so"):
                    found.append(os.path.join(root, f))
        return found
