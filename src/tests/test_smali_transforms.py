"""Test smali_transforms helpers — neutralize / early_return / idempotency."""
from __future__ import annotations

from patcher.smali_transforms import (
    block_is_neutral,
    early_return,
    method_pattern,
    neutralize,
)


def _method(name: str, ret: str, body: str) -> str:
    return (
        f".method public {name}() {ret}\n"
        f"{body}"
        ".end method\n"
    )


class TestEarlyReturn:
    def test_void(self):
        assert "return-void" in early_return("void")

    def test_object(self):
        assert "return-object v0" in early_return("object")

    def test_bool(self):
        assert "return v0" in early_return("bool")

    def test_int(self):
        assert "return v0" in early_return("int")


class TestBlockIsNeutral:
    def test_neutral_void(self):
        block = ".method public x()V\n    .locals 0\n    return-void\n.end method"
        assert block_is_neutral(block)

    def test_not_neutral(self):
        block = (
            ".method public x()V\n    .locals 1\n"
            "    invoke-virtual {}, Lx;->y()V\n    return-void\n.end method"
        )
        assert not block_is_neutral(block)


class TestNeutralize:
    def test_rewrites_and_counts(self):
        content = _method("check", "V", "    .locals 1\n    invoke-static {}, Lx;->a()V\n    return-void\n")
        new, n = neutralize(content, ((None, "check", "void"),))
        assert n == 1
        assert "invoke-static" not in new
        assert "return-void" in new

    def test_idempotent(self):
        content = _method("check", "V", "    .locals 1\n    invoke-static {}, Lx;->a()V\n    return-void\n")
        new, n1 = neutralize(content, ((None, "check", "void"),))
        _, n2 = neutralize(new, ((None, "check", "void"),))
        assert n1 == 1
        assert n2 == 0

    def test_native_skipped(self):
        content = ".method public native check()V\n.end method\n"
        new, n = neutralize(content, ((None, "check", "void"),))
        assert n == 0
        assert new == content

    def test_abstract_skipped(self):
        content = ".method public abstract check()V\n.end method\n"
        _, n = neutralize(content, ((None, "check", "void"),))
        assert n == 0

    def test_class_hint_scopes(self):
        content = _method("check", "V", "    .locals 0\n    return-void\n")
        # hint not in path -> untouched
        _, n = neutralize(content, (("okhttp3/CertificatePinner", "check", "void"),), "com/example/App.smali")
        assert n == 0

    def test_class_hint_matches(self):
        content = _method("check", "V", "    .locals 1\n    invoke-static {}, Lx;->a()V\n    return-void\n")
        _, n = neutralize(content, (("okhttp3/CertificatePinner", "check", "void"),), "com/okhttp3/CertificatePinner.smali")
        assert n == 1

    def test_all_overloads(self):
        content = (
            ".method public checkServerTrusted(Ljava/security/cert/X509Certificate;Ljava/lang/String;)V\n"
            "    .locals 1\n    invoke-virtual {}, Lx;->a()V\n    return-void\n.end method\n"
            ".method public checkServerTrusted(Ljava/security/cert/X509Certificate;[Ljava/security/Principal;)V\n"
            "    .locals 1\n    invoke-virtual {}, Lx;->b()V\n    return-void\n.end method\n"
        )
        new, n = neutralize(content, ((None, "checkServerTrusted", "void"),))
        assert n == 2
        assert "invoke-virtual" not in new

    def test_method_pattern_compiles(self):
        assert method_pattern("foo").search(".method public foo()V\n.end method")


class TestAnnotationSkipped:
    def test_annotation_method_untouched(self):
        content = (
            ".method public check()V\n"
            "    .annotation runtime Lx;\n    .end annotation\n"
            "    .locals 0\n    return-void\n.end method\n"
        )
        _, n = neutralize(content, ((None, "check", "void"),))
        assert n == 0
