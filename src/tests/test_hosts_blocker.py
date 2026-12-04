"""Test HostsBlocker — valid domains only, no section headers / patterns."""
import os
import tempfile
from pathlib import Path

from patcher.hosts_blocker import HostsBlocker


def _read_hosts(tmp: str) -> list[str]:
    p = Path(tmp) / "hosts.lp"
    return p.read_text(encoding="utf-8").splitlines()


def test_section_headers_and_patterns_skipped():
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "smali"))
        n = HostsBlocker(tmp, log_callback=lambda *_: None).patch()
        assert n > 0
        lines = _read_hosts(tmp)
        body = [ln for ln in lines if not ln.startswith("#")]
        # No LP section headers or URL substring patterns leak through.
        assert all("[HTTP]" not in ln and "[ALL_STRINGS]" not in ln
                   for ln in body)
        assert all(ln.startswith("0.0.0.0 ") for ln in body)
        # A known domain from the asset is present.
        assert any(ln.endswith(" doubleclick.net") for ln in body)
        # Substring patterns ("/ads", "advert") must not become hosts entries.
        assert not any(ln.endswith(" /ads") for ln in body)
        assert not any(ln.endswith(" advert") for ln in body)


def test_entries_are_deduplicated():
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "smali"))
        HostsBlocker(tmp, log_callback=lambda *_: None).patch()
        body = [
            ln for ln in _read_hosts(tmp) if not ln.startswith("#")
        ]
        assert len(body) == len(set(body))


def test_include_apex_widens_hosts():
    class _ApexHostsBlocker(HostsBlocker):
        include_apex = True

    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "smali"))
        base = HostsBlocker(tmp, log_callback=lambda *_: None).patch()
    with tempfile.TemporaryDirectory() as tmp2:
        os.makedirs(os.path.join(tmp2, "smali"))
        apexed = _ApexHostsBlocker(tmp2, log_callback=lambda *_: None).patch()
        body = [ln for ln in _read_hosts(tmp2) if not ln.startswith("#")]
    # The shipped list has simple three-label hosts, so apex mode adds more.
    assert apexed > base
    assert any(ln.endswith(" googlesyndication.com") for ln in body)
