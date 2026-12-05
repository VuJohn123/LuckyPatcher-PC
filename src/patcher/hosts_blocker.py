"""Hosts blocker — generates ad-blocking hosts file from AdsBlockList."""
from __future__ import annotations

import logging

from patcher.ads_blocklist import _section_hosts, parse_ads_blocklist
from patcher.base import BasePatcher

logger = logging.getLogger(__name__)


class HostsBlocker(BasePatcher):
    # Off by default: also emit the apex of each simple three-label host
    # (ads.example.com -> example.com). Flip to True to widen blocking.
    include_apex = False

    def patch(self) -> int:
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent.parent
        src = root / "assets" / "AdsBlockList.txt"
        out = Path(self.decompiled_path) / "hosts.lp"

        # Parse the LP-format file (respects [HTTP] / [ALL_STRINGS] sections).
        http, strings = parse_ads_blocklist(str(src))
        hosts = _section_hosts([*http, *strings],
                               include_apex=self.include_apex)
        entries = [f"0.0.0.0 {d}" for d in hosts]

        try:
            out.write_text(
                "# Lucky Patcher PC hosts block\n" + "\n".join(entries) + "\n",
                encoding="utf-8",
            )
        except OSError as e:
            self._log_traced(f"[!] hosts write fail: {e}")
            return 0
        self._log_traced(f"[✔] Hosts block: {len(entries)} entries")
        return len(entries)
