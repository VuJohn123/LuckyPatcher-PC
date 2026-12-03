"""Test FlagSecurePatcher — FLAG_SECURE (0x2000) stripped, idempotent."""
import os
import tempfile

from patcher.flag_secure_patcher import FlagSecurePatcher


def _patch(tmp: str, content: str):
    p = os.path.join(tmp, "smali", "com", "example", "Lock.smali")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(content)
    n = FlagSecurePatcher(tmp, log_callback=lambda *_: None).patch()
    with open(p, encoding="utf-8") as f:
        return n, f.read()


def test_addflags_2000_zeroed():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(tmp,
            ".class public Lcom/example/Lock;\n"
            ".method public onCreate(Landroid/os/Bundle;)V\n"
            "    .locals 1\n"
            "    const/16 v0, 0x2000\n"
            "    invoke-virtual {v0}, Landroid/view/Window;->addFlags(I)V\n"
            "    return-void\n"
            ".end method\n",
        )
        assert n >= 1
        assert "const/16 v0, 0x0" in content
        assert "0x2000" not in content


def test_setflags_same_reg_noop():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(tmp,
            ".class public Lcom/example/Lock;\n"
            ".method public a()V\n"
            "    .locals 1\n"
            "    const/16 v0, 0x2000\n"
            "    invoke-virtual {v0, v0}, Landroid/view/Window;->setFlags(II)V\n"
            "    return-void\n"
            ".end method\n",
        )
        assert n >= 1
        assert "0x2000" not in content


def test_unrelated_const_untouched():
    with tempfile.TemporaryDirectory() as tmp:
        original = (
            ".class public Lcom/example/App;\n"
            ".method public a()V\n"
            "    .locals 1\n"
            "    const/16 v0, 0x2000\n"
            "    invoke-virtual {v0}, Lcom/x;->use(I)V\n"
            "    return-void\n.end method\n"
        )
        n, content = _patch(tmp, original)
        assert n == 0
        assert content == original


def test_idempotent():
    with tempfile.TemporaryDirectory() as tmp:
        src = (
            ".class public Lcom/example/Lock;\n"
            ".method public a()V\n"
            "    .locals 1\n"
            "    const/16 v0, 0x2000\n"
            "    invoke-virtual {v0}, Landroid/view/Window;->addFlags(I)V\n"
            "    return-void\n.end method\n"
        )
        assert _patch(tmp, src)[0] >= 1
        p = FlagSecurePatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() == 0
