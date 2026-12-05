"""Tests for core/output_namer.py — filename building + home-made [Beta] tag."""
from __future__ import annotations

from core.output_namer import build_output_filename
from core.version import HOMEBREW_TAG


def test_plain_build_has_no_beta_tag_when_origin_none():
    fn = build_output_filename(
        "com.example.app", ["iap_dex", "license"], origin=None
    )
    assert fn == "com.example.app.IAP-Dex.License.apk"
    assert HOMEBREW_TAG not in fn


def test_homebrew_default_appends_beta_tag():
    fn = build_output_filename("com.example.app", ["iap_dex"])
    # Default origin is "homebrew" → every Lucky Patcher PC build is marked beta.
    assert fn == f"com.example.app.IAP-Dex.{HOMEBREW_TAG}.apk"


def test_homebrew_explicit_origin():
    fn = build_output_filename(
        "com.foo.Bar", ["ads_reward"], origin="homebrew"
    )
    assert fn.endswith(f"{HOMEBREW_TAG}.apk")
    assert "Reward-Grant" in fn


def test_empty_modes_still_tagged():
    fn = build_output_filename("com.x.y", [], origin="homebrew")
    assert fn == f"com.x.y.Patched.{HOMEBREW_TAG}.apk"
