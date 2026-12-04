"""Test ads blocklist patcher."""
import os
import tempfile

from patcher.ads_blocklist import (
    AdsBlocklistPatcher,
    _section_hosts,
    apex_of,
    validate_blocklist,
)


def _write(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(content)


def test_remove_ad_urls():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(tmp, "smali", "A.smali")
        _write(smali, (
            '.class public LA;\n'
            '    const-string v0, "https://googleads.g.doubleclick.net/x"\n'
        ))
        patcher = AdsBlocklistPatcher(tmp)
        count = patcher.remove_ad_urls_from_smali()
        assert count >= 1
        with open(smali) as f:
            assert "doubleclick.net" not in f.read()


def test_remove_ad_urls_multiple_domains_single_pass():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(tmp, "smali", "A.smali")
        _write(smali, (
            '.class public LA;\n'
            '    const-string v0, "https://googlesyndication.com/a"\n'
            '    const-string v1, "https://applovin.com/b"\n'
            '    const-string v2, "https://example.com/keep"\n'
        ))
        patcher = AdsBlocklistPatcher(tmp)
        assert patcher.remove_ad_urls_from_smali() == 1
        with open(smali) as f:
            content = f.read()
        assert "googlesyndication.com" not in content
        assert "applovin.com" not in content
        assert '"https://example.com/keep"' in content
        assert content.count('"http://127.0.0.1"') == 2


def test_remove_ad_strings_exact_literals():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(tmp, "smali", "A.smali")
        _write(smali, (
            '.class public LA;\n'
            '    const-string v0, "doubleclick.net"\n'
            '    const-string v1, "example.com"\n'
        ))
        patcher = AdsBlocklistPatcher(tmp)
        assert patcher.remove_ad_strings() == 1
        with open(smali) as f:
            content = f.read()
        assert '"doubleclick.net"' not in content
        assert '"example.com"' in content


def test_make_ads_offline():
    with tempfile.TemporaryDirectory() as tmp:
        smali = os.path.join(tmp, "smali", "A.smali")
        _write(smali, (
            '.class public LA;\n'
            '.method public static isOnline()Z\n'
            '    .locals 1\n'
            '    const/4 v0, 0x1\n'
            '    return v0\n'
            '.end method\n'
        ))
        patcher = AdsBlocklistPatcher(tmp)
        count = patcher.make_ads_offline()
        assert count == 1


# ============================================================
# validate_blocklist (blocklist_check tool)
# ============================================================
def test_validate_clean_blocklist():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "AdsBlockList.txt")
        _write(path, (
            "[HTTP]\n"
            "doubleclick.net\n"
            "/ads\n"
            "[ALL_STRINGS]\n"
            "admob.com\n"
            "https://ads.example.com/track\n"
        ))
        report = validate_blocklist(path)
        assert report["ok"] is True
        assert report["errors"] == []
        assert report["http"] == 2
        assert report["strings"] == 2
        # doubleclick.net + admob.com survive the hosts filter; /ads and the
        # full URL (has a scheme/path) do not.
        assert report["hosts"] == 2


def test_validate_duplicate_is_error():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "AdsBlockList.txt")
        _write(path, (
            "[HTTP]\n"
            "doubleclick.net\n"
            "DoubleClick.NET\n"
            "[ALL_STRINGS]\n"
            "admob.com\n"
        ))
        report = validate_blocklist(path)
        assert report["ok"] is False
        assert any("duplicate" in e for e in report["errors"])


def test_validate_whitespace_is_error():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "AdsBlockList.txt")
        _write(path, (
            "[HTTP]\n"
            "lg u+ad\n"
            "[ALL_STRINGS]\n"
            "admob.com\n"
        ))
        report = validate_blocklist(path)
        assert report["ok"] is False
        assert any("whitespace" in e for e in report["errors"])


def test_validate_missing_section():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "AdsBlockList.txt")
        _write(path, "[HTTP]\ndoubleclick.net\n")
        report = validate_blocklist(path)
        assert report["ok"] is True  # missing ALL_STRINGS is a warning only
        assert any("ALL_STRINGS" in w for w in report["warnings"])


def test_validate_shipped_blocklist_is_clean():
    """The real assets/AdsBlockList.txt must always pass."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)
    )))
    path = os.path.join(root, "assets", "AdsBlockList.txt")
    if not os.path.exists(path):
        return  # asset not present in this checkout
    report = validate_blocklist(path)
    assert report["ok"] is True, report["errors"]
    assert report["hosts"] > 0


# ============================================================
# Apex collapsing (off by default)
# ============================================================
def test_apex_of_simple_three_label():
    assert apex_of("ads.example.com") == "example.com"


def test_apex_of_multi_tld_is_none():
    # a.co.uk must NOT collapse to co.uk (middle label is a known SLD).
    assert apex_of("x.example.co.uk") is None  # 4 labels -> None anyway
    assert apex_of("a.co.uk") is None
    # .co is a real TLD, so ads.example.co -> example.co is correct.
    assert apex_of("ads.example.co") == "example.co"


def test_apex_of_two_or_four_labels_is_none():
    assert apex_of("example.com") is None
    assert apex_of("a.b.example.com") is None


def test_section_hosts_without_apex():
    hosts = _section_hosts(["ads.example.com", "other.test.net"])
    assert hosts == ["ads.example.com", "other.test.net"]


def test_section_hosts_with_apex():
    hosts = _section_hosts(
        ["ads.example.com", "other.test.net"], include_apex=True,
    )
    assert "ads.example.com" in hosts
    assert "example.com" in hosts
    assert "other.test.net" in hosts
    assert "test.net" in hosts


def test_validate_blocklist_apex_count():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "AdsBlockList.txt")
        _write(path, (
            "[HTTP]\n"
            "ads.example.com\n"
            "[ALL_STRINGS]\n"
            "track.other.net\n"
        ))
        base = validate_blocklist(path)
        apexed = validate_blocklist(path, include_apex=True)
        assert apexed["hosts"] == base["hosts"] + 2
