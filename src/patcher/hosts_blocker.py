"""Hosts blocker — generates ad-blocking hosts file from AdsBlockList."""
from __future__ import annotations

import logging

from patcher.ads_blocklist import _DOMAIN_RE, parse_ads_blocklist
from patcher.base import BasePatcher

logger = logging.getLogger(__name__)


class HostsBlocker(BasePatcher):
    def patch(self) -> int:
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent.parent
        src = root / "assets" / "AdsBlockList.txt"
        out = Path(self.decompiled_path) / "hosts.lp"

        # Parse the LP-format file (respects [HTTP] / [ALL_STRINGS] sections).
        http, strings = parse_ads_blocklist(str(src))
        entries: list[str] = []
        seen: set[str] = set()
        for raw in (*http, *strings):
            d = raw.strip().lower().lstrip(".")
            if d and d not in seen and _DOMAIN_RE.match(d):
                seen.add(d)
                entries.append(f"0.0.0.0 {d}")

        try:
            out.write_text(
                "# LP-PC hosts block\n" + "\n".join(entries) + "\n",
                encoding="utf-8",
            )
        except OSError as e:
            self._log_traced(f"[!] hosts write fail: {e}")
            return 0
        self._log_traced(f"[✔] Hosts block: {len(entries)} entries")
        return len(entries)
