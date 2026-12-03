"""
SSL pinning bypass patcher — neutralize the Java-layer certificate checks.

This is the gateway mode for traffic analysis: once the app stops pinning,
its API / license / IAP traffic becomes observable through a proxy. Targets
(all Java/smali, no native work):

  - OkHttp3 ``CertificatePinner.check(...)``            -> return-void
  - custom ``X509TrustManager.checkServerTrusted(...)`` -> return-void
    (both the ``String`` and ``Principal[]`` overloads; ``checkClientTrusted``
    too, so mutual-TLS clients don't fail closed)
  - ``WebViewClient.onReceivedSslError(...)``           -> ``handler.proceed()``

Honest scope (surfaced in the tooltip / findings): this does **not** defeat
native/BoringSSL pinning or server-side certificate pinning. It is the
static, Java-layer bypass that covers the large majority of apps.

Conservative & idempotent: abstract/native methods and methods carrying
``.annotation`` blocks are skipped; a second run patches 0 files.
"""
from __future__ import annotations

import logging
import re

from patcher.base import BasePatcher
from patcher.smali_transforms import block_is_neutral, neutralize

logger = logging.getLogger(__name__)

# (class-hint, method, return-kind) handled by the generic neutralizer.
_TARGETS: tuple[tuple[str | None, str, str], ...] = (
    ("okhttp3/CertificatePinner", "check", "void"),
    (None, "checkServerTrusted", "void"),
    (None, "checkClientTrusted", "void"),
)

# Files worth reading at all (path / body prefilter).
_KEYWORDS = (
    "CertificatePinner",
    "checkServerTrusted",
    "checkClientTrusted",
    "X509TrustManager",
    "onReceivedSslError",
    "TrustManager",
    "SSLContext",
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

            content, _ = neutralize(content, _TARGETS, norm)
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
