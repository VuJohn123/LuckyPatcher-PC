"""Test conflict detector."""
from core.patch_conflict_detector import (
    analyze_mode_selection,
    detect_conflicts,
)


def test_no_conflict_between_different():
    conflicts = detect_conflicts(["license", "ads_offline"])
    assert conflicts == []


def test_conflict_manifest_ads_vs_change_perms():
    conflicts = detect_conflicts(["ads", "change_perms"])
    # cả hai dùng AndroidManifest.xml
    assert len(conflicts) == 1
    m1, m2, targets = conflicts[0]
    assert "AndroidManifest.xml" in targets


def test_conflict_iap_dex_and_iap_proxy():
    conflicts = detect_conflicts(["iap_dex", "iap_proxy"])
    assert len(conflicts) == 1


def test_multiple_conflicts():
    conflicts = detect_conflicts(["ads", "change_perms", "clone"])
    # ads vs change_perms, ads vs clone, change_perms vs clone
    assert len(conflicts) == 3


def test_empty_modes():
    assert detect_conflicts([]) == []


def test_single_mode():
    assert detect_conflicts(["license"]) == []


# ============================================================
# Layer 2 — LP-GUI-researched rule engine
# ============================================================
def _messages(warnings):
    return " | ".join(w.message for w in warnings)


def test_iap_methods_are_mutually_exclusive_hard():
    warns = analyze_mode_selection(["iap:dex", "iap:proxy"])
    hard = [w for w in warns if w.severity == "hard"]
    assert len(hard) == 1
    assert hard[0].kind == "mutually_exclusive"
    assert set(hard[0].modes) == {"iap_dex", "iap_proxy"}


def test_resign_identities_are_mutually_exclusive():
    warns = analyze_mode_selection(
        ["resign:original_signature", "resign:copy_signature"]
    )
    assert any(
        w.severity == "hard"
        and set(w.modes) == {"resign_original", "resign_copy_sig"}
        for w in warns
    )


def test_license_auto_vs_inverse_warns():
    warns = analyze_mode_selection(["license:auto", "license:reverse"])
    assert any(set(w.modes) == {"license", "license_reverse"} for w in warns)


def test_fake_archive_ordering_warning():
    warns = analyze_mode_selection(
        ["signature:fake_archive", "signature:remove_integrity"]
    )
    ordering = [w for w in warns if w.kind == "ordering"]
    assert ordering
    assert "last" in ordering[0].message.lower()


def test_fake_archive_alone_has_no_ordering_warning():
    warns = analyze_mode_selection(["signature:fake_archive"])
    assert not any(w.kind == "ordering" for w in warns)


def test_sig_disable_on_original_warns_when_combined():
    warns = analyze_mode_selection(
        ["signature:disable_verify", "license:auto"]
    )
    assert any(
        w.kind == "ordering" and "original" in w.message.lower()
        for w in warns
    )


def test_memory_conflict_prone_on_large_selection():
    warns = analyze_mode_selection(
        ["ads:other", "license:auto", "ads:offline", "resign:change_name"]
    )
    assert any(w.kind == "memory" for w in warns)


def test_no_conflicts_for_clean_selection():
    assert analyze_mode_selection(
        ["license:auto", "ads:remove_links", "resign:change_name"]
    ) == []


def test_analyze_accepts_canonical_names():
    # Pipeline passes mapped names; both forms must behave the same.
    a = analyze_mode_selection(["iap_dex", "iap_proxy"])
    b = analyze_mode_selection(["iap:dex", "iap:proxy"])
    assert [w.modes for w in a] == [w.modes for w in b]


def test_analyze_empty():
    assert analyze_mode_selection([]) == []
