"""Tests for core.findings_i18n — display-time finding localization."""
from __future__ import annotations

from core.findings_i18n import localize_finding, localize_findings
from core.i18n import set_language


def _reset():
    set_language("en")


class TestEnglishPassthrough:
    def test_license_title_unchanged_in_en(self):
        _reset()
        f = {"type": "license", "color": "green",
             "title": "License Verification Found",
             "description": "Class: Lcom/x;", "details": []}
        out = localize_finding(f)
        assert out["title"] == "License Verification Found"
        assert out["description"] == "Class: Lcom/x;"

    def test_packer_name_extracted_in_en(self):
        _reset()
        f = {"type": "packer", "color": "red",
             "title": "Packed: PairIP",
             "description": "APK packed by a hard protector."}
        out = localize_finding(f)
        assert out["title"] == "Packed: PairIP"

    def test_unknown_type_untouched(self):
        _reset()
        f = {"type": "mystery", "title": "X", "description": "Y"}
        out = localize_finding(f)
        assert out["title"] == "X"
        assert out["description"] == "Y"

    def test_input_not_mutated(self):
        _reset()
        f = {"type": "ads", "color": "blue",
             "title": "Google Ads Detected",
             "description": "Ad networks: AdMob", "details": ["AdMob"]}
        localize_finding(f)
        assert f["title"] == "Google Ads Detected"


class TestVietnamese:
    def test_license_title_translated(self):
        set_language("vi")
        try:
            f = {"type": "license", "color": "green",
                 "title": "License Verification Found",
                 "description": "Class: Lcom/x;", "details": []}
            out = localize_finding(f)
            assert out["title"] == "Tìm thấy xác minh giấy phép"
            assert out["description"] == "Lớp: Lcom/x;"
        finally:
            _reset()

    def test_ads_networks_translated(self):
        set_language("vi")
        try:
            f = {"type": "ads", "color": "blue",
                 "title": "Google Ads Detected",
                 "description": "Ad networks: AdMob",
                 "details": ["AdMob", "Unity"]}
            out = localize_finding(f)
            assert "Mạng quảng cáo" in out["description"]
            assert "AdMob, Unity" in out["description"]
        finally:
            _reset()

    def test_packer_name_preserved(self):
        set_language("vi")
        try:
            f = {"type": "packer", "color": "yellow",
                 "title": "Packed: MyPacker",
                 "description": "APK has obfuscation"}
            out = localize_finding(f)
            assert "MyPacker" in out["title"]
        finally:
            _reset()

    def test_components_counts_translated(self):
        set_language("vi")
        try:
            f = {"type": "components",
                 "title": "App Components",
                 "description": "Activities: 3, Services: 1, "
                                "Receivers: 2, Providers: 0"}
            out = localize_finding(f)
            assert "3" in out["description"]
            assert "Hoạt động" in out["description"]
        finally:
            _reset()


class TestLocalizeList:
    def test_empty_list(self):
        assert localize_findings([]) == []

    def test_mixed_list_translated(self):
        set_language("vi")
        try:
            findings = [
                {"type": "no_ads", "color": None,
                 "title": "Google Ads", "description": "Not detected"},
                {"type": "license", "color": "green",
                 "title": "License Verification Found",
                 "description": "Class: Lx;"},
            ]
            out = localize_findings(findings)
            assert out[0]["description"] == "Không phát hiện"
            assert out[1]["title"] == "Tìm thấy xác minh giấy phép"
            # Original list untouched.
            assert findings[1]["title"] == "License Verification Found"
        finally:
            _reset()


class TestLimitFindings:
    """Server-side/native integrity-limit findings must localize (regression:
    they used to fall through to English inside a localized UI)."""

    def test_play_integrity_localized_vi(self):
        set_language("vi")
        try:
            f = {"type": "limit_play_integrity", "color": "orange",
                 "title": "Server-Side Integrity (Play Integrity)",
                 "description": "Play Integrity API detected (Lcom/x;).",
                 "details": ["Lcom/x;"], "severity": "hard"}
            out = localize_finding(f)
            assert out["title"] == "Tính toàn vẹn phía máy chủ (Play Integrity)"
            assert "Lcom/x;" in out["description"]
            # English must be gone.
            assert "Play Integrity API detected" not in out["description"]
        finally:
            _reset()

    def test_play_integrity_english_passthrough(self):
        _reset()
        f = {"type": "limit_play_integrity", "color": "orange",
             "title": "Server-Side Integrity (Play Integrity)",
             "description": "Play Integrity API detected (Lcom/x;).",
             "details": ["Lcom/x;"], "severity": "hard"}
        out = localize_finding(f)
        assert out["title"] == "Server-Side Integrity (Play Integrity)"
        assert "Play Integrity API detected" in out["description"]

    def test_defense_in_depth_count_and_names(self):
        set_language("vi")
        try:
            f = {"type": "limit_defense_in_depth", "color": "orange",
                 "title": "Stacked Defenses (defense-in-depth)",
                 "description": "2 checks",
                 "details": ["limit_play_integrity", "limit_safetynet"],
                 "severity": "hard"}
            out = localize_finding(f)
            assert "2" in out["description"]
            assert "limit_play_integrity, limit_safetynet" in out["description"]
        finally:
            _reset()

    def test_every_limit_family_localized(self):
        set_language("vi")
        try:
            for suffix in ("play_integrity", "safetynet", "server_license",
                           "server_receipt", "play_update", "asset_delivery",
                           "native_pairip"):
                f = {"type": f"limit_{suffix}", "color": "orange",
                     "title": "x", "description": "y",
                     "details": ["Lcom/x;"], "severity": "hard"}
                out = localize_finding(f)
                # Title must be translated (never the English placeholder "x").
                assert out["title"] != "x", suffix
        finally:
            _reset()


class TestEmptyDetailFallback:
    """Synthetic app-list findings have no details; localize must not emit
    awkward placeholders like 'Ad networks: ' or '0 patch(es) found'."""

    def test_ads_without_details_uses_title(self):
        _reset()
        f = {"type": "ads", "color": "blue",
             "title": "Google Ads Detected", "description": "Ads found"}
        out = localize_finding(f)
        assert out["description"] == "Google Ads Detected"

    def test_custom_patch_without_details_uses_title(self):
        _reset()
        f = {"type": "custom_patch", "color": "yellow",
             "title": "Custom Patch Available",
             "description": "Custom patch available"}
        out = localize_finding(f)
        assert out["description"] == "Custom Patch Available"

    def test_protected_type_localized(self):
        set_language("vi")
        try:
            f = {"type": "protected", "color": "red",
                 "description": "Không thể vá"}
            out = localize_finding(f)
            assert out["description"] == "Không thể vá"
        finally:
            _reset()
