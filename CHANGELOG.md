# Changelog

## Unreleased
- feat(ui): organize `RebuildTreeDialog` into two top-level sections — **📱 Original Lucky Patcher (Others)** (license / ads / iap / other) and **🛠 Custom** (every new feature, headed by the rewarded-ad leaf then the themed tweak groups) — so the home-made additions are acknowledged together. A group key of `None` renders leaves directly under a section. Removed the redundant "(Beta)" suffix from the three beta leaf labels (`ads.reward`, `tweaks.ssl_pinning`, `tweaks.anti_analysis`) since they now live under Custom. 2 new i18n keys (`rebuild_tree.section.{original,custom}`) × 16 locales; `i18n_sync check` OK. Section tests added.
- feat(ui): organize the 11 Tweaks & Network modes for browsing. (1) Split the flat "Tweaks & Network" tree group into 4 themed sub-groups — 🔒 Network & TLS, 🕵️ Privacy, 📸 Capture & UI, 🐞 Debug & Data — via a shared `TWEAKS_TREE_STRUCTURE` constant in `rebuild_tree_dialog.py`. (2) New dedicated `TweaksDialog` (`ui/tweaks_dialog.py`): a focused, categorized picker (reusing `TWEAKS_TREE_STRUCTURE`) reachable from a "🔧 More Tweaks & Network" button in both `MenuOfPatchesDialog` and `MenuOfPatchesTreeDialog` (new `open_tweaks` action, SAFE, visible in all UI modes); emits a comma-joined mode string routed through the existing `_on_rebuild_submit` pipeline path. (3) Source already sectioned by theme in `mode_registry`/`ui_mode`. 8 new i18n keys (4 group labels + menu button + 3 dialog strings) translated into all 16 locales, old `rebuild_tree.group.tweaks` removed (`i18n_sync check` OK). New `test_ui_tweaks_dialog.py` (16 tests) + wiring tests.
- feat(modes): 11 new "Tweaks & Network" patch modes, all reachable from `RebuildTreeDialog` (new group) and the CLI `--mode`/`multi:` strings. Shared `patcher/smali_transforms.py` (idempotent, conservative method neutralizer) + `patcher/manifest_flag_patcher.py` (set/remove `<application>` attrs). Modes: `net:ssl_pinning` (OkHttp `CertificatePinner` + `X509TrustManager` + WebView `onReceivedSslError` → proceed; Java layer only, no native/SSV claim), `net:cleartext`, `ui:flag_secure` (0x2000 → 0x0), `ui:force_update`, `ui:rating_prompt`, `debug:debuggable`, `backup:enable`, `anti:analysis` (root/emulator/Frida → false), `privacy:trackers` (Firebase/Crashlytics/AppsFlyer/Adjust/Mixpanel), `native:ssl_unpin` (research stub, safe no-op). Manifest editors are serialized via a `manifest_group` and added to `needs_resources`. Registered in mode_registry / lazy_loader / ui_mode (risk) and translated into all 16 locales (814 keys, `i18n_sync check` OK). 58 new tests; suite 2434 passed, 8 skipped.
- fix(ads/ui): make `ads:reward` reachable in the default GUI - add a "Rewarded ad → instant reward" button to `MenuOfPatchesDialog` (emits `ads:reward`, gated on an ads finding), an `ads:reward` leaf in `RebuildTreeDialog` (preselectable), and register the action in `core/ui_mode.py` (CAUTION). Translate the new reward keys into all 16 locales (793 total) - the initial English-only sync caused a language mismatch.
- feat(ads): new `ads:reward` mode (`AdsRewardPatcher`) - "zero-length rewarded ad, still grants the reward". Three recompile-safe tiers: Tier 1 reward-fire (self-validating - derives the listener register from the real `show(...)` signature and only emits an `invoke` the listener interface actually declares, with a constructable reward `.class`; AdMob + AppLovin MAX modeled), Tier 2 ready/load shaping across 10+ SDKs, Tier 3 app-level completion heuristic (boolean-only, ad-package-scoped). Wired through mode_registry / lazy_loader / output_namer (`Reward-Grant`) / ads dialog / patches tree / MCP. Documented limit: cannot beat server-side verification (AdMob SSV / RevenueCat / ironSource S2S).
- feat(branding): mark every LP-PC build as home-made **Beta** - `build_output_filename(..., origin="homebrew")` appends `[Beta]` before `.apk`, the detail page shows a colored "Beta, not from real LuckyPatcher" caption on patched builds, and the watermark records `origin:"homebrew-beta"`.
- fix(signer): AOSP `.pk8` keys are DER-encoded - convert to PEM before `openssl pkcs12` (signing with platform/media/shared/testkey previously failed with "Could not find or decode private key"); add uber-apk-signer (v1+v2+v3) as a fallback when `apksigner`/`keytool` are absent (JRE-only installs). Verified end-to-end: a real APK signed with the bundled AOSP keys reports `signature verified [v2, v3]`.
- fix(tools): smali/baksmali have no release assets on `google/smali` - fall back to the official Bitbucket downloads so a fresh machine gets all four essential tools.
- feat(tools): download missing Java tools (apktool, smali, baksmali, uber-apk-signer; optional bundletool) from official GitHub releases - auto-installed at GUI/CLI start, or via `python tools/scripts/fetch_tools.py`; downloads are ZIP-validated and atomic, and a missing tool now fails with an actionable message instead of a raw `java` error. GDA stays optional/proprietary.
- docs: correct the "bundled tools" claims (README, DEPLOYMENT, tools README) - JARs are git-ignored and fetched, not shipped.
- feat(download): real APK download flow - search Google Play and F-Droid directly, show result cards with app info, resolve names/packages/store URLs, download APKPure APK/XAPK and F-Droid packages, validate archives, and keep the flow off the UI thread via signals.
- feat(i18n): expand from 8 to 16 locales (`fr, de, it, ja, ko, ar, hi, th`) with full 741-key translations; add `assets/i18n/languages.json` registry (code, English name, native name, RTL) that drives `SUPPORTED_LANGUAGES` and the native-name toolbar combo.
- feat(i18n): Arabic RTL layout switching; retire the duplicated `lang_names.*` keys.
- feat(i18n): add `tools/scripts/i18n_sync.py` (`check` / `sync` / `add`) backed by `src/core/i18n_sync.py` - validates key parity, placeholders, HTML tags, duplicate/empty keys, manifest/file consistency, and literal `t()` usage; CI runs the check.
- test: add `test_i18n_sync.py`, derive the persistence test from the manifest, and cover the 16-entry combo + RTL switch; suite 2315 passed, 8 skipped.
- lint: `ruff check src` = 0, `mypy src` = 0.

## Low-end device research (measured on 4-core, Python 3.11)
| metric | value | notes |
|---|---:|---|
| `import androguard.core.apk` | 0.89 s | 106 top-level modules loaded |
| `APK(Test.apk)` parse | 1.83 s | peak RSS 112 MB |
| `APK + all getters` | 2.06 s | permissions, activities, services, receivers, providers, package, version |
| `import PyQt6.QtWidgets` | 0.28 s | |
| Full analyzer startup (import) | 1.27 s | `import scanner.analyzer` |
| `orjson` vs `json` | 10.9x | orjson 46 ms / 200 dumps vs stdlib 500 ms |
| Python `-O` startup | no gain | 1.27 s both; bytecode optimizations don't offset cold cache |
| `regex` package | not installed | stdlib `re` used (fallback in `core/regex_safe.py`) |
| Binary manifest prototype | 47 ms read + 0 ms parse | Exact match on package/version/perms(25)/activities(73)/services(15)/receivers(9)/providers(13) vs androguard 1031 ms |
| Analyzer memory (Test.apk) | peak RSS 200 MB, traced 200 MB | 67k classes, 9 owners, 8 string hits; dropping `_dex_cache` leaves 94 MB |

### Low-end recommendations
1. **Use `orjson` (already present with fallback)** - 10x faster JSON I/O in cache/smali_utils.
2. **Lazy androguard import** - defer `APK` import to worker thread; saves 0.9 s cold start + 1.8 s parse on GUI load. (GUI already defers `scanner.analyzer` to `_analyze_worker`).
3. **Stdlib binary manifest parser** - 47 ms vs 1031 ms; exact field parity for analyzer needs (package, version, permissions, component counts). Can be a drop-in replacement with androguard fallback for edge cases.
4. **Consider `--no-dex-cache` flag** - dropping `_dex_cache` after indexing reduces RSS by ~100 MB (200 -> 94 MB) with no perf penalty.
5. **Keep `regex` package optional** - stdlib `re` is sufficient; the 1031 ms manifest parse is in androguard's binary XML, not regex.

## 1.5.0
- CLI + GUI patcher (license/ads/IAP/signature/resign modes)
- Adaptive config, SafetyGuard, trace_id, pytest-qt UI tests
- Tools autodownload, XAPK/APKS convert, AIDL proxy

## 1.6.0 (2026-11-14)
- fix(analyzer): license detection false positive on `Adjust` `LicenseData` DTO - requires real license-check method evidence (`checkLicense`, `isLicensed`, `checkAccess`, `allow`, `verify`, `licenseRequest`) for weakly named classes; strong names (`/licensing/`, `LicenseCheck`, `LicenseValidator`, `LicenseClient`, `LicenseActivity`, `LVLCheck`) accepted as-is.
- fix(analyzer): root detection false positive on SDK-only probes (GameAnalytics `GAPlatform`, Firebase `CommonUtils`, Unity Ads `Device`, BidMachine `DeviceInfo`/`DeviceUtils`, `gatewayprotocol` `hasRooted`) - hits are now attributed by owner class; SDK-owned probes report informational (`color: None`) "No - app code does not check root; only bundled SDKs probe for it (BidMachine, Firebase/Crashlytics, GameAnalytics, Unity Ads, Unity Ads bidding)" instead of red alarm.
- fix(analyzer): PairIP license finding now reports canonical package `com/pairip/licensecheck` instead of whichever inner class sorts first.
- perf(analyzer): shared structural `DexIndex` (string_ids/type_ids/method_ids parsed once) replaces per-check ASCII regex sweeps. `analyze(force)` on 84 MB / 9-dex Test.apk: **70.6 s -> 4.1 s (17.3x)**.
  - dex index build: 2.86 s (67,135 classes, 9 method owners)
  - packer: 0.42 s (reuses index)
  - license: 0.14 s (substring scan 22x faster than regex over 67k classes)
  - root/LP: 0.00 s (index already has string hits)
- perf(dex_index): candidate-name memoization in method_ids loop cuts 1.56 s -> 1.11 s; needle scan restricted to string-data region (25 MB of 62 MB) cuts 0.94 s -> 0.41 s; `classes_lower` precomputed eliminates repeated `.lower()` calls.
- perf(license): `classes_containing_any(("licens","lvl"))` substring scan replaces `_LICENSE_RE` regex (0.69 s -> 0.03 s for 67k names).
- test: regression tests for both false positives (4 license, 5 root attribution) + E2E guard relaxed from `full_scan_dt > 5.0` to `> 1.0` (old floor assumed slow path).
- lint: `ruff check src` = 0, `mypy src` = 0.
- test suite: 1918 passed, 1 failed (pre-existing UI flake in `test_ui_apk_detail_widget.py::TestRepopulate::test_populate_resets_scroll_to_top`, passes in isolation 1.69 s), 8 skipped, 182.7 s.
- research: LP-GUI (27 UI screenshots, 4-layer architecture), LP-DeCodes (full v12.10.4 smali/manifest/keys) analyzed and mapped.
- docs: CHANGELOG.md, KNOW.md, RESEARCH.md updated with perf numbers, low-end findings, and LP original architecture.