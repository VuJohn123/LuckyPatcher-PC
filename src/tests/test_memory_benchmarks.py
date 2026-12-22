"""Memory benchmarks (W4) — pytest wrapper.

Wraps :mod:`tools.scripts.memory_benchmarks` so the hot-path memory checks run
under pytest. These are *reported/sanity* benchmarks: memory varies between
runs and machines, so we assert only boundedness/sanity (cache under cap,
finite per-key memory, lookups return strings) — never absolute thresholds.

Usage:
    python -m pytest src/tests/test_memory_benchmarks.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT / "tools" / "scripts") not in sys.path:
    sys.path.insert(0, str(_ROOT / "tools" / "scripts"))

from memory_benchmarks import (  # noqa: E402
    benchmark_apk_cache_under_cap,
    benchmark_i18n_t_lookup,
    benchmark_scan_subnet_import,
)


class TestAPKCacheMemory:
    def test_cache_stays_under_cap(self):
        res = benchmark_apk_cache_under_cap(entries=1200)
        assert res["bounded"] is True
        assert res["cache_files"] <= res["cap"]
        assert isinstance(res["peak_traced_mb"], float)
        assert res["peak_traced_mb"] >= 0

    def test_cap_constant(self):
        from core.smali_utils import APKCache  # noqa: WPS433

        assert APKCache._MAX_CACHE_ENTRIES == 500


class TestI18nTLookupMemory:
    def test_per_key_memory_finite(self):
        res = benchmark_i18n_t_lookup(distinct_keys=2000)
        assert res["all_strings"] is True
        assert res["per_key_bytes"] >= 0
        assert res["distinct_keys"] == 2000

    def test_lookups_return_strings(self):
        # Deterministic spot check independent of the benchmark runner.
        from core.i18n import set_language, t  # noqa: WPS433

        set_language("en")
        for key in (
            "main_window.title",
            "settings.language",
            "device_connect.scan_subnet",
        ):
            assert isinstance(t(key), str)


class TestScanSubnetImportMemory:
    def test_import_is_callable_and_finite(self):
        res = benchmark_scan_subnet_import()
        assert res["scan_subnet_callable"] is True
        assert isinstance(res["rss_delta_mb"], float)
