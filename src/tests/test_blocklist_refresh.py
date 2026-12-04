"""Test blocklist_refresh pure helpers (no network).

The tool lives in tools/scripts (excluded from ruff/mypy), so it is loaded by
path. Only the pure, offline functions are exercised — the fetch path is
network-bound and intentionally not tested here.
"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "blocklist_refresh",
    ROOT / "tools" / "scripts" / "blocklist_refresh.py",
)
assert _spec and _spec.loader
refresh_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(refresh_mod)


def test_domains_from_hosts_and_adblock():
    text = "\n".join([
        "! comment",
        "0.0.0.0 ads.example.com",
        "||tracker.example.net^",
        "||sub.example.co.uk^",
        "not a domain line",
        "# another comment",
    ])
    doms = refresh_mod._domains_from(text)
    assert "ads.example.com" in doms
    assert "tracker.example.net" in doms
    assert "sub.example.co.uk" in doms
    assert all("." in d for d in doms)


def test_domains_from_ignores_comments():
    assert refresh_mod._domains_from("! ads.example.com\n# x") == set()


def test_apex_two_labels():
    assert refresh_mod._apex("ads.example.com") == "example.com"
    assert refresh_mod._apex("a.b.example.com") == "example.com"


def test_refresh_reports_new_domains(tmp_path, monkeypatch):
    block = tmp_path / "AdsBlockList.txt"
    block.write_text(
        "[HTTP]\ndoubleclick.net\n[ALL_STRINGS]\nadmob.com\n",
        encoding="utf-8",
    )
    # Stub the network fetch to avoid real HTTP.
    monkeypatch.setitem(
        refresh_mod.SOURCES, "Test",
        "https://example.invalid/list.txt",
    )
    monkeypatch.setattr(
        refresh_mod, "_fetch",
        lambda url: "||newad.example.com^\n||doubleclick.net^\n",
    )
    report = refresh_mod.refresh(block, strict=False)
    # newad.example.com is new; doubleclick.net is already shipped.
    assert "newad.example.com" in report["new"]
    assert "doubleclick.net" not in report["new"]
    assert report["per_source"]["Test"] >= 1
