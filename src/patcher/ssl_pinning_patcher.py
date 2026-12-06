"""
SSL pinning bypass patcher — neutralize the Java-layer certificate checks.

This is the gateway mode for traffic analysis: once the app stops pinning, its
API / license / IAP traffic becomes observable through a proxy. Targets (all
Java/smali, no native work — see ``native_ssl_patcher`` for the .so layer):

  - OkHttp3 ``CertificatePinner.check(...)`` / ``check$okhttp``  -> return-void
  - OkHttp2 ``com.squareup.okhttp.CertificatePinner.check``     -> return-void
  - custom ``X509TrustManager.checkServerTrusted(...)`` (void)  -> return-void
    (both the ``String`` and ``Principal[]`` overloads; ``checkClientTrusted``
    too, so mutual-TLS clients don't fail closed)
  - ``X509TrustManagerExtensions.checkServerTrusted(...)`` (3-arg, returns the
    chain) -> return the input chain
  - Conscrypt ``TrustManagerImpl.verifyChain(...)`` -> return the input chain
    (this also defeats Network-Security-Config <pin-set> pins)
  - ``X509TrustManager.getAcceptedIssuers()`` -> empty array (apps that iterate
    the issuers no longer NPE)
  - ``HostnameVerifier.verify(...)`` (OkHttp ``OkHostnameVerifier`` + generic
    javax.net.ssl implementations) -> return true
  - TrustKit ``checkServerTrusted`` -> return-void
  - ``WebViewClient.onReceivedSslError(...)`` -> ``handler.proceed()``

A structural fallback additionally neutralizes a renamed (R8-obfuscated) OkHttp
``check`` / ``check$okhttp`` when the file carries OkHttp pinning signals
(``SSLPeerUnverifiedException`` / ``sha256/``) but the class hint missed.

Honest scope (surfaced in the tooltip / findings): this does **not** defeat
native/BoringSSL pinning (covered separately) or server-side certificate
pinning. It is the static, Java-layer bypass that covers the large majority of
apps.

Conservative & idempotent: abstract/native methods and methods carrying
``.annotation`` blocks are skipped; a second run patches 0 files.
"""
from __future__ import annotations

import logging
import re

from patcher.base import BasePatcher
from patcher.smali_transforms import (
    block_is_neutral,
    neutralize_typed,
)

logger = logging.getLogger(__name__)

# Return-type descriptors used to disambiguate overloads.
_VOID = "V"
_BOOL = "Z"
_CERT_CHAIN = "[Ljava/security/cert/X509Certificate;"
_X509_LIST = "Ljava/util/List;"

# (class-hint, method, return-type filter, return-kind) handled by the typed
# neutralizer. ``None`` return filter = match any overload.
_TARGETS: tuple[tuple[str | None, str, str | None, str], ...] = (
    # --- OkHttp CertificatePinner (v3 void, v4 check$okhttp, v2 squareup) ---
    ("okhttp3/CertificatePinner", "check", _VOID, "void"),
    ("okhttp3/CertificatePinner", "check$okhttp", _VOID, "void"),
    ("com/squareup/okhttp/CertificatePinner", "check", None, "void"),
    # --- X509TrustManager: void checks -> no-op; 3-arg -> return the chain ---
    (None, "checkServerTrusted", _VOID, "void"),
    (None, "checkClientTrusted", _VOID, "void"),
    ("X509TrustManagerExtensions", "checkServerTrusted", _X509_LIST, "chain"),
    # --- Conscrypt platform trust path (also covers NSC pin-sets) ---
    ("com/android/org/conscrypt/TrustManagerImpl", "verifyChain",
     _CERT_CHAIN, "chain"),
    # --- TrustKit ---
    ("com/datatheorem/android/trustkit", "checkServerTrusted", _VOID, "void"),
    # --- getAcceptedIssuers -> empty array (any X509TrustManager) ---
    (None, "getAcceptedIssuers", _CERT_CHAIN, "empty_array"),
    # --- TrustRootIndex -> empty array (OkHttp platform trust) ---
    (None, "findSubjectTrustRoot", _CERT_CHAIN, "empty_array"),
    # --- HostnameVerifier.verify -> true (OkHttp + generic) ---
    ("okhttp3/internal/tls/OkHostnameVerifier", "verify", _BOOL, "true"),
    ("javax/net/ssl/HostnameVerifier", "verify", _BOOL, "true"),
    ("com/google/android/gms/ads", "verify", _BOOL, "true"),
    # --- React Native / generic OkHttp CertificatePinner (obfuscated) ---
    ("com/facebook/react/modules/network", "check", _VOID, "void"),
    # --- io.netty SSL handler (no-op the handshake pin check) ---
    ("io/netty/handler/ssl", "verify", _BOOL, "true"),
)

# Structural fallback for R8-renamed OkHttp: a boolean/void ``check`` in a file
# that still carries OkHttp pinning signals.
_OBFUSCATED_OKHTTP: tuple[tuple[str | None, str, str | None, str], ...] = (
    (None, "check", _VOID, "void"),
    (None, "check$okhttp", _VOID, "void"),
)
_OKHTTP_SIGNALS = ("SSLPeerUnverifiedException", "sha256/", "CertificatePinner")

# Files worth reading at all (path / body prefilter).
_KEYWORDS = (
    "CertificatePinner",
    "checkServerTrusted",
    "checkClientTrusted",
    "X509TrustManager",
    "X509TrustManagerExtensions",
    "TrustManagerImpl",
    "conscrypt",
    "getAcceptedIssuers",
    "findSubjectTrustRoot",
    "TrustRootIndex",
    "HostnameVerifier",
    "OkHostnameVerifier",
    "verifyChain",
    "datatheorem",
    "netty",
    "react/modules/network",
    "onReceivedSslError",
    "TrustManager",
    "SSLContext",
    "SSLPeerUnverifiedException",
)

# onReceivedSslError(WebView, SslErrorHandler, SslError) — force proceed().
_SSL_ERROR_PATTERN = re.compile(
    r"\.method\s+" + r"(?:(?:public|private|protected|static|final)\s+)+"
    r"onReceivedSslError\([^)]*\)[^\n]*\n"
    r".*?"
    r"\.end\s+method",
    re.DOTALL,
)


class SSLPinningPatcher(BasePatcher):
    """Neutralize Java-layer SSL pinning checks (early return / proceed)."""

    def patch(self) -> int:
        self._log_traced(
            "[*] [SSLPinning] Neutralizing Java-layer certificate checks"
        )

        def _transform(content: str, filepath: str) -> str | None:
            norm = filepath.replace("\\", "/")
            original = content

            content, _ = neutralize_typed(content, _TARGETS, norm)
            # Structural fallback for obfuscated OkHttp only when the class-hint
            # pass found nothing AND the file carries pinning signals.
            if content == original and any(
                sig in content for sig in _OKHTTP_SIGNALS
            ):
                content, _ = neutralize_typed(
                    content, _OBFUSCATED_OKHTTP, norm,
                )
            content = self._neutralize_ssl_error(content)

            return content if content != original else None

        return self.patch_files(
            _transform,
            prefilter_keywords=_KEYWORDS,
            label="SSLPinning",
        )

    @staticmethod
    def _neutralize_ssl_error(content: str) -> str:
        """Rewrite onReceivedSslError bodies to call ``handler.proceed()``.

        ``p2`` is the ``SslErrorHandler`` for the (always non-static)
        instance method, independent of the ``.locals`` count.
        """

        def _repl(m: re.Match) -> str:
            full = m.group(0)
            head = full.split("\n", 1)[0]
            if " abstract" in head or " native" in head:
                return full
            if ".annotation" in full:
                return full
            if block_is_neutral(full):
                return full
            body = (
                "    .locals 0\n"
                "    invoke-virtual {p2}, Landroid/webkit/"
                "SslErrorHandler;->proceed()V\n"
                "    return-void\n"
            )
            return head + "\n" + body + ".end method"

        return _SSL_ERROR_PATTERN.sub(_repl, content)
