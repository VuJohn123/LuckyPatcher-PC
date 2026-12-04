"""Test SSLPinningPatcher — Java-layer certificate checks neutralized."""
import os
import tempfile

from patcher.ssl_pinning_patcher import SSLPinningPatcher


def _w(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def _r(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def _patch(tmp: str, rel: str, content: str):
    p = os.path.join(tmp, "smali", *rel.split("/"))
    _w(p, content)
    n = SSLPinningPatcher(tmp, log_callback=lambda *_: None).patch()
    return n, _r(p)


def test_okhttp_check_server_trusted_neutralized():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "com/okhttp3/CertificatePinner.smali",
            ".class public Lcom/okhttp3/CertificatePinner;\n"
            ".method public check(Ljava/lang/String;Ljava/util/List;)V\n"
            "    .locals 2\n"
            "    invoke-static {}, Lcom/x;->verify()V\n"
            "    return-void\n"
            ".end method\n",
        )
        assert n >= 1
        assert "invoke-static" not in content


def test_x509_check_server_trusted_two_overloads():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "com/example/MyTrustManager.smali",
            ".class public Lcom/example/MyTrustManager;\n"
            ".method public checkServerTrusted(Ljava/security/cert/X509Certificate;Ljava/lang/String;)V\n"
            "    .locals 1\n    invoke-virtual {}, Lx;->a()V\n    return-void\n.end method\n"
            ".method public checkServerTrusted(Ljava/security/cert/X509Certificate;[Ljava/security/Principal;)V\n"
            "    .locals 1\n    invoke-virtual {}, Lx;->b()V\n    return-void\n.end method\n",
        )
        assert n >= 1  # one file patched
        assert "invoke-virtual" not in content  # both overloads neutralized


def test_webview_ssl_error_proceeds():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "com/example/MyWebViewClient.smali",
            ".class public Lcom/example/MyWebViewClient;\n"
            ".method public onReceivedSslError(Landroid/webkit/WebView;Landroid/webkit/SslErrorHandler;Landroid/net/http/SslError;)V\n"
            "    .locals 0\n"
            "    invoke-virtual {p2}, Landroid/webkit/SslErrorHandler;->cancel()V\n"
            "    return-void\n"
            ".end method\n",
        )
        assert n >= 1
        assert "->proceed()V" in content
        assert "->cancel()V" not in content


def test_native_method_not_rewritten():
    with tempfile.TemporaryDirectory() as tmp:
        n, _ = _patch(
            tmp, "com/okhttp3/CertificatePinner.smali",
            ".class public Lcom/okhttp3/CertificatePinner;\n"
            ".method public native check(Ljava/lang/String;Ljava/util/List;)V\n"
            ".end method\n",
        )
        assert n == 0


def test_unrelated_file_untouched():
    with tempfile.TemporaryDirectory() as tmp:
        original = (
            ".class public Lcom/example/App;\n"
            ".method public build()V\n    .locals 0\n    return-void\n.end method\n"
        )
        n, content = _patch(tmp, "com/example/App.smali", original)
        assert n == 0
        assert content == original


def test_idempotent():
    with tempfile.TemporaryDirectory() as tmp:
        rel = "com/okhttp3/CertificatePinner.smali"
        _w(
            os.path.join(tmp, "smali", *rel.split("/")),
            ".class public Lcom/okhttp3/CertificatePinner;\n"
            ".method public check(Ljava/lang/String;Ljava/util/List;)V\n"
            "    .locals 1\n    invoke-static {}, Lx;->v()V\n    return-void\n.end method\n",
        )
        p = SSLPinningPatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 1
        assert p.patch() == 0


def test_getacceptedissuers_empty_array():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "com/example/MyTrustManager.smali",
            ".class public Lcom/example/MyTrustManager;\n"
            ".method public getAcceptedIssuers()[Ljava/security/cert/X509Certificate;\n"
            "    .locals 1\n    invoke-virtual {}, Lx;->load()[Ljava/security/cert/X509Certificate;\n"
            "    move-result-object v0\n    return-object v0\n.end method\n",
        )
        assert n >= 1
        assert "new-array" in content
        assert "invoke-virtual" not in content


def test_x509trustmanagerextensions_returns_chain():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "android/net/http/X509TrustManagerExtensions.smali",
            ".class public Landroid/net/http/X509TrustManagerExtensions;\n"
            ".method public checkServerTrusted([Ljava/security/cert/X509Certificate;Ljava/lang/String;Ljava/lang/String;)Ljava/util/List;\n"
            "    .locals 1\n    invoke-virtual {}, Lx;->verify()Ljava/util/List;\n"
            "    move-result-object v0\n    return-object v0\n.end method\n",
        )
        assert n >= 1
        assert "return-object p1" in content
        assert "invoke-virtual" not in content


def test_conscrypt_verifychain_returns_chain():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "com/android/org/conscrypt/TrustManagerImpl.smali",
            ".class public Lcom/android/org/conscrypt/TrustManagerImpl;\n"
            ".method public verifyChain([Ljava/security/cert/X509Certificate;Ljava/lang/String;)[Ljava/security/cert/X509Certificate;\n"
            "    .locals 1\n    invoke-virtual {}, Lx;->check()V\n    return-object v0\n.end method\n",
        )
        assert n >= 1
        assert "return-object p1" in content


def test_hostnameverifier_returns_true():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "okhttp3/internal/tls/OkHostnameVerifier.smali",
            ".class public Lokhttp3/internal/tls/OkHostnameVerifier;\n"
            ".method public verify(Ljava/lang/String;Ljavax/net/ssl/SSLSession;)Z\n"
            "    .locals 1\n    invoke-virtual {}, Lx;->match()Z\n    move-result v0\n    return v0\n.end method\n",
        )
        assert n >= 1
        assert "const/4 v0, 0x1" in content
        assert "invoke-virtual" not in content


def test_okhttp_v2_squareup_check_neutralized():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "com/squareup/okhttp/CertificatePinner.smali",
            ".class public Lcom/squareup/okhttp/CertificatePinner;\n"
            ".method public check(Ljava/lang/String;Ljava/util/List;)V\n"
            "    .locals 1\n    invoke-static {}, Lx;->pin()V\n    return-void\n.end method\n",
        )
        assert n >= 1
        assert "invoke-static" not in content


def test_trustkit_check_neutralized():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "com/datatheorem/android/trustkit/TrustKit.smali",
            ".class public Lcom/datatheorem/android/trustkit/TrustKit;\n"
            ".method public checkServerTrusted(Ljava/security/cert/X509Certificate;Ljava/lang/String;)V\n"
            "    .locals 1\n    invoke-virtual {}, Lx;->validate()V\n    return-void\n.end method\n",
        )
        assert n >= 1
        assert "invoke-virtual" not in content
