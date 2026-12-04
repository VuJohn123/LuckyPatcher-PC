"""Test RatingPromptPatcher — in-app rating prompts suppressed."""
import os
import tempfile

from patcher.rating_prompt_patcher import RatingPromptPatcher


def _patch(tmp: str, content: str):
    p = os.path.join(tmp, "smali", "com", "example", "Rate.smali")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(content)
    n = RatingPromptPatcher(tmp, log_callback=lambda *_: None).patch()
    with open(p, encoding="utf-8") as f:
        return n, f.read()


def test_show_rate_dialog_void():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(tmp,
            ".class public Lcom/example/Rate;\n"
            ".method public showRateDialog(Landroid/app/Activity;)V\n"
            "    .locals 1\n    invoke-virtual {p1}, Lcom/x;->show()V\n    return-void\n.end method\n",
        )
        assert n >= 1
        assert "invoke-virtual" not in content


def test_should_show_false():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(tmp,
            ".class public Lcom/example/Rate;\n"
            ".method public shouldShowRateDialog()Z\n"
            "    .locals 1\n    invoke-static {}, Lx;->due()Z\n    move-result v0\n    return v0\n.end method\n",
        )
        assert n >= 1
        assert "const/4 v0, 0x0" in content


def test_request_review_void():
    with tempfile.TemporaryDirectory() as tmp:
        n, _ = _patch(tmp,
            ".class public Lcom/example/Rate;\n"
            ".method public requestReview(Landroid/app/Activity;)V\n"
            "    .locals 1\n    invoke-virtual {p1}, Lcom/x;->go()V\n    return-void\n.end method\n",
        )
        assert n >= 1


def test_idempotent():
    with tempfile.TemporaryDirectory() as tmp:
        src = (
            ".class public Lcom/example/Rate;\n"
            ".method public showRateDialog(Landroid/app/Activity;)V\n"
            "    .locals 1\n    invoke-virtual {p1}, Lcom/x;->show()V\n    return-void\n.end method\n"
        )
        assert _patch(tmp, src)[0] >= 1
        assert RatingPromptPatcher(tmp, log_callback=lambda *_: None).patch() == 0


def test_appirater_show_rate_dialog():
    with tempfile.TemporaryDirectory() as tmp:
        p = os.path.join(
            tmp, "smali", "com", "dlewandowski", "appirater", "Appirater.smali",
        )
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(
                ".class public Lcom/dlewandowski/appirater/Appirater;\n"
                ".method public showRateDialog(Landroid/app/Activity;)V\n"
                "    .locals 1\n    invoke-virtual {p1}, Lcom/x;->show()V\n    return-void\n.end method\n"
            )
        n = RatingPromptPatcher(tmp, log_callback=lambda *_: None).patch()
        with open(p, encoding="utf-8") as f:
            content = f.read()
        assert n >= 1
        assert "invoke-virtual" not in content


def test_on_rate_button_click_void():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(tmp,
            ".class public Lcom/example/Rate;\n"
            ".method public onRateButtonClick(Landroid/view/View;)V\n"
            "    .locals 1\n    invoke-virtual {}, Lx;->open()V\n    return-void\n.end method\n",
        )
        assert n >= 1
        assert "invoke-virtual" not in content


def test_should_show_rating_false():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(tmp,
            ".class public Lcom/example/Rate;\n"
            ".method public shouldShowRating()Z\n"
            "    .locals 1\n    invoke-static {}, Lx;->due()Z\n    move-result v0\n    return v0\n.end method\n",
        )
        assert n >= 1
        assert "const/4 v0, 0x0" in content
