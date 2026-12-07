# Changelog

## 5.8.0 — 2026-12-07

- **Version bump**: v5.7.0 → v5.8.0. No user-facing changes; aligns `src/core/version.py` (single source of truth) and `pyproject.toml` with the production-readiness release.

## 5.7.0 — 2026-12-06

### Added
- **Advanced Intelligence & Adaptive Patch Recommendation System** (`core/patch_recommender.py`): a pure, evidence-bound engine that turns analyzer findings into a prioritised plan. Each recommendation carries `necessity`/`effectiveness`/`compatibility`/`impact` scores → priority, the triggering **evidence**, **dependencies**, **conflicts** (reusing `analyze_mode_selection`), a concrete **execution order** (fake-archive last, sig-disable original-only, IAP methods exclusive, license Auto→Inverse→Extreme fallback), and **honest limits MAXED**: server/native checks (`limit_*`, `native_*`, `severity:"hard"` — Play Integrity, SafetyNet/Play Protect, SSV, DRM, native PairIP VM) are Report+Warn with `client_patchable:false` and never a "bypass". The detail page shows a slim **"Recommended Patches" banner**; the full prioritised, evidence-tagged plan opens in a **dialog** (`ui/recommendation_dialog.py`) with one-click **"Select these modes"** (pre-selects the Menu of Patches — you still press Build), plus a proactive status-bar notification when a strong mechanism is found. Companion modes (auto-repeat / save / backup) suggested for IAP/license.
- **Accurate cloud/special ADB connect templates** (`core/adb_connect.py`, `ui/device_connect_dialog.py`): per-provider structs (command + "where to get it" hint) for **Appetize.io, Genymotion Cloud, Corellium, BrowserStack, Sauce Labs, AWS Device Farm, Samsung Remote Test Lab, Custom** — commands verified against each provider's own docs. The dialog shows the hint under the picker; the bogus Firebase command was removed.

### Changed
- **Top switches retranslate on language change**: `ToggleSwitch`/`SwitchesPanel` gained `retranslate()`, called from `main_window._on_language_changed`, so Billing/Proxy/Auto-repeat/Save/Reset update live (previously stayed English). Corrected `it` (`Procura`→`Proxy`, `Risparmia`→`Salva`), `th` proxy (`หนังสือมอบฉันทะ`→`พร็อกซี`), and post-emoji spacing (it/ja/th).
- **MCP protocol currency + self-healing start**: `initialize` now returns `protocolVersion 2025-06-18` and adds spec-allowed `logging`/`completions` capability objects (alongside the object `tools`/`resources`/`prompts`). "Start MCP" pre-probes `127.0.0.1:8765` and **reuses an already-running server** instead of spawning a doomed process, and the HTTP server logs its name/version/capabilities at startup.
- **Device-connect wizard — subnet scan + cloud providers**: Quick scan sweeps the *whole local subnet* (default /24) concurrently and no longer suggests the ADB server port `5037`. New i18n keys × 16 locales (952 → 953 keys).

### Fixed
- **MCP `prompts/get` now spec-compliant (prompts load)**: the handler returned each message's `content` as a raw string and passed through the helpers' `"role": "system"`, but MCP only allows role ∈ {user, assistant} and a content-block **object**. Strict clients (e.g. OpenCode) rejected every prompt with `Invalid result for prompts/get` before the workflow could start. The handler now normalises each message (system→user, string→`{"type":"text","text":…}`) for all 8 prompts, preserving their names and text. (Restart the GUI MCP once so the new server process is used.)
- **MCP `tools/call` now spec-compliant (real tool use)**: the handler returned the raw tool dict as the JSON-RPC `result`, but MCP requires a content-block list. It now returns `{"content": [{"type":"text","text": …}], "isError": …}`, so strict clients (e.g. OpenCode) can actually consume tool output — the `initialize` handshake worked but real use did not. (Restart the GUI MCP once so the new server process is used.)
- **MCP `initialize` rejected by strict clients**: `capabilities.tools/resources/prompts` were emitted as booleans but the spec (and OpenCode's schema) requires objects — now proper capability objects, so the server connects instead of failing with `Invalid result for initialize`.

### Fixed (v5.7.0 production-readiness follow-up)
- **MCP start/stop loop fixed**: "Start MCP" reusing an already-running server previously set `_mcp_proc = None` while reporting running=True, so "Stop" never terminated the external server — Start/Stop looped forever. The reuse path now tracks the server via an `_ExternalMCPProc` sentinel so Stop clears the handle correctly.
- **`manage_patches` remove no longer fake-succeeds**: returned `{"success": True, "message": "Remove not fully implemented"}`; now returns an honest `{"success": False, "error": "Remove not implemented"}`.
- **`archive_utils` no longer swallows failures**: `archive_via_7z`/`extract_via_7z` returned `True` on 7z failure / rename failure / missing archive; now return `False` so callers detect and report errors honestly.

### Changed (v5.7.0 production-readiness follow-up)
- **Device apps load off the UI thread**: `load_device_apps()` ran `adb shell pm list packages` (15s timeout) on the UI thread, blocking startup; it now runs on a worker thread and marshals results back via a `device_apps_ready` signal. `APK.get_package()` identity resolution (`open_compatible_patches`) is likewise deferred to a worker thread so the local-file androguard parse never blocks the UI.
- **Subnet scan cancel-responsive**: `scan_subnet()` submitted every probe upfront, so cancelling couldn't stop in-flight work; probes are now submitted in batches of 64 with the cancel event checked between batches, so cancel stops promptly.
- **Icon pixmap memoized by path**: `QPixmap` decode cached by icon path in the app list (`_ICON_CACHE`) and detail header (`_DETAIL_ICON_CACHE`), avoiding re-decoding the same icon once per row/render.
- **APKCache hash by (path, size, mtime)**: `get_cache_path()` previously read the whole APK for a full-file MD5 on every check/save; now keys by cheap `os.stat()` (self-invalidates on size/mtime change). Cache dir is capped at 500 entries with oldest-first eviction on save.
- **`t()` memoized per (key, lang)**: `findings_i18n` cached translated strings so a detail page issuing 2–5 `t()` calls per finding across dozens of findings skips repeated dict traversal; keyed by current language so a runtime language switch recomputes.
- **pyproject.toml version drift fixed**: project `version` was `1.5.0` while `core/version.py` says `5.7.0`; now `5.7.0` (single source of truth remains `core/version.py`).

### Added (v5.7.0 production-readiness follow-up)
- **GitHub Actions CI workflow**: `.github/workflows/ci.yml` runs ruff + `i18n_sync.py check` + `blocklist_check.py check` as hard gates and pytest as a soft gate on Windows (push/PR to main).
- **Startup update-check dialog notifies via Report+Warn**: the cached online check (`update_checker.check_online`) now surfaces available updates in an opt-in `QMessageBox` dialog instead of only logging; choosing Yes opens the Tools page for manual review (never silent auto-apply). New `updates_available_title` i18n key translated across all 16 locales.

## 5.6.0 — 2026-12-06

### Added
- **MCP streamable-HTTP transport** (`src/mcp/http_server.py`, `python -m src.mcp --http`): binds `127.0.0.1:8765/mcp` so remote MCP clients (e.g. OpenCode `{"type":"remote","url":...}`) connect instead of getting `ECONNREFUSED`. The GUI "Start MCP" now launches this transport; stdio remains the default.
- **Per-mode descriptions in the Menu of Patches**: each leaf now shows a collapsible, grey "Explanation" row (expand the ▶ arrow). Signature labels unshortened ("Sig Disable" → "Signature Disable", etc.).
- **Editable Settings config editor**: every scalar *and* list value is now editable (double-click; lists are comma-separated). Root cause was that `QTreeWidgetItem` defaults omit `ItemIsEditable`; editable cells are now tinted and badged.
- **Real APK icons**: imported APKs extract their own launcher icon (`core/apk_icon.py`, androguard `get_app_icon`) and show it in the detail header and app list (emoji only as fallback).
- **Device-connect wizard** (`ui/device_connect_dialog.py`, `core/adb_connect.py`): installed-apps empty state ("No devices connected?") with a Setup wizard — `ip:port` connect, common-port quick scan, and a green-tick readiness checklist.
- **Online update check** (`core/update_checker.py`, Toolbox → "Check for Updates"): cached (12h) check of `version.json` + a remote `patches.json` index; non-blocking check at startup; honest Report+Warn offline.

### Changed
- **Tool updater correctness**: `_is_newer` no longer flags an *unknown* local version as an update (fixed "1.3.0 → 1.3.0" false positives when `java` wasn't on PATH); equal versions are never "newer"; the 24h cache self-heals stale false positives.
- **Update-All crash fixed** (exit `0xC0000005`): worker threads now marshal log output through a `pyqtSignal` instead of touching Qt widgets off the UI thread.
- **Docs merged**: `DEPLOYMENT.md` → `PRODUCTION.md` (§11), `RESEARCH.md` → `KNOW.md` (§19 research appendix); MCP `file://research` now serves the merged appendix. `mcp_started` i18n text no longer says "(stdio)".
- i18n: new keys added and translated across all 16 locales (menu descriptions, settings editor, device-connect wizard, update check).

## 5.5.0 — 2026-12-05

### Added
- **`net:offline`** mode — app-wide boolean network-check neutralizer (`NetOfflinePatcher`); generalises `ads:offline` to the whole app, boolean-only (`)Z`) so int helpers are untouched.
- **`privacy:strip_dangerous_perms`** mode — one-shot curated dangerous-permission stripper (`DangerousPermissionStripper`); env `LP_STRIP_DANGEROUS_PERMS` adds to the curated floor.
- **`integrity:disable_crc`** mode — client-side boolean CRC/checksum self-check disabler (`CRCDisablePatcher`), precise `)Z` targeting.
- `patcher/detector_patterns.py` — shared detector-name registry (root/emulator/frida/cloner) used by `anti:analysis` and `sig_integrity` so they never drift.

### Changed
- **Strengthened every detector:**
  - `anti:analysis` — new **cloner / VirtualApp / parallel-space / multi-account** category + `cloner` toggle; expanded root (Magisk/Zygisk/Knox), emulator (BlueStacks/Nox/LDPlayer/MuMu/Genymotion), Frida (server/gadget/ptrace/TracerPid) name sets.
  - `sig_integrity` — cloner/virtual-environment names + more CRC/hash variants.
  - `license` — Samsung / Huawei / Microsoft Store class targets + keywords.
  - `iap:dex` — Huawei / Samsung / Xiaomi / Amazon / Oculus strong signals.
  - `net:ssl_pinning` — TrustRootIndex / findSubjectTrustRoot / React Native / netty targets.
  - `pairip` — extra `com/pairip/*` onCreate / checkLicense gates.
  - `privacy:trackers` — OpenTelemetry / PostHog / Umeng / Alibaba / Baidu / Cloudflare / Vungle / ironSource analytics.
  - `ads:reward` — Meta / Xiaomi / Amazon / Vungle ready+load targets.
  - `ui:force_update` / `ui:rating_prompt` — extra version-gate / rating-gate names.

## 5.4.0 — 2026-12-05

### Added
- `PRODUCTION.md` — operational/support reference (platforms, tools, honest-degradation contract, GDA stance, MCP parity, AIDL vs HTTP proxy, CI gate).
- `TRANSLATIONS.md` — long-horizon locale contribution guide + target-language backlog.
- MCP parity: `patch_apk` now accepts the **full** GUI mode set (from `mode_registry` + `lazy_loader`), plus new tools `system_tool`, `check_tool_updates`, `apply_tool_updates`. Enforced by `test_mcp_parity.py`.
- End-to-end AIDL proxy test (`test_aidl_proxy_e2e.py`) and i18n language-registry smoke test (`test_i18n_languages.py`).

### Fixed
- AIDL proxy is now actually injected: the generated proxy `smali` dir is registered via `pipeline_executor.set_aidl_proxy_dir` and consumed by the `aidl_proxy` mode (previously generated but orphaned / could raise on the missing `proxy_source_dir`).

### Changed
- GDA documented as optional / bring-your-own / unsupported / not bundled (stays OFF by default).

## 5.3.0 — 2026-12-05

### Added
- "Update All" button in the Tools page — download + install available tool updates from the GUI (with automatic re-check).
- `adb` (Google platform-tools) is now fetched by `tools/scripts/fetch_tools.py` (extracted into `tools/bin`, `--no-adb` to skip).
- Adaptive tuner now also tunes `pipeline.gc_control` and `pipeline.max_decompile_retries` (runs on every pipeline build, not only startup).

### Changed
- "Clone App" moved from the toolbox grid into the patch tree's **Other** section.
- Tools table is more compact (shorter fixed height, scroll kept) so it no longer dominates the page.
- `updater.update_url` in Settings now actually drives the update check (no longer a dead value).
- GDA is never auto-enabled (proprietary / not bundled); analyzer code kept for compatibility.

### Fixed
- `Run.bat` auto-bootstraps `.venv` on a fresh machine (uv → `python -m venv`) and falls back to system Python; `StartVenv.cmd` now creates the venv if missing.
- MCP server launches with no console window (no "Starting MCP server…" popup) and reports the real project version.
- Tool version detection: uber-apk-signer version is detected; `latest_asset` picks the highest-version asset (no more stale 2.5.2 smali fallback).
- Config editor now saves nested values (e.g. `auto_tune.safety.*`) instead of a literal dotted key that reverted (the "read-only" symptom).
- AIDL proxy generation no longer errors when the package folder is empty.

## 5.2.0 — 2026-12-05

### Added
- In-app self-updater — delta update from GitHub releases, keeps your data.
- Automatic GitHub releases — a source `.zip` is published on each version bump.
- Real app icons — downloaded APKs show their store icon in the analyzer.
- Lucky Patcher window & taskbar icon.
- Patch-conflict warnings before building (advisory; never blocks).
- Automatic tool updates (opt-in) and bundletool auto-install.

### Changed
- Window title now shows the full version (e.g. 5.2.0).
- All 16 translations kept at key parity.

### Fixed
- CI now publishes releases reliably.

## 5.1.0 — 2026-12-05
- feat(pass5): eight-part UX/automation pass (research-backed, honest scope). (1) **Patch-conflict rules** — `core/patch_conflict_detector.py` gains `analyze_mode_selection()` encoding LP-GUI's own menu rules (alternative IAP methods `iap:dex` vs `iap:proxy` are mutually exclusive; `resign:original_signature` vs `resign:copy_signature` are exclusive resign identities; license Auto vs Auto-Inverse detect opposite conditions; `signature:fake_archive` must run LAST; `signature:disable_verify` only helps the ORIGINAL apk; memory-conflict-prone "other/special" patches on a large selection). Wired into `pipeline_executor.execute_modes` as **Report+Warn** `[i] [conflict]` log lines — non-blocking, a conflict never gates. The original target-overlap `detect_conflicts()` is preserved. (2) **Bundletool auto-install** — `tool_setup.ensure_tools`/`missing_tools` now default `include_optional=True` so bundletool is fetched too; `failed_tools()` is essential-only (a failed bundletool download is non-fatal via new `failed_optional_tools()`); fixed the `tools/bin/` vs `tools/` path mismatch in `bundletool_utils._find_bundletool_jar` (now resolves via `tool_setup.tools_root`/`bin_dir`, prefers `bin/`, falls back to legacy). (3) **Tool auto-update** — `tool_updater.apply_tool_update`/`apply_all_updates` actually download + atomically replace a newer tool (old jar kept as `.bak` for rollback, update cache invalidated); gated by `LP_TOOL_AUTO_UPDATE=1` (`auto_update_enabled()`), wired into the GUI tools-update check. (4) **Project self-updater** — new `core/self_updater.py` downloads the CI release `.zip` (not a full repo/git clone) and does a **delta apply**: only changed/new files are written, user data/machine paths are preserved (`_PROTECTED`), originals backed up under `workspace/updates/`; wired into the GUI update dialog via an "Update now" button. Honest limit: the download unit is the release zip (GitHub exposes no per-file release URLs) — the *apply* is delta. (5) **Auto GitHub releases** — `.github/workflows/ci.yml` release job is now idempotent: it reads the version from `src/core/version.py`, skips if the `v<version>` release already exists (so a commit without a version bump makes no duplicate release), generates the changelog from `## Unreleased`, and publishes `LuckyPatcher-PC-v<version>.zip`. (6) **Versioned title** — window title is built from `core.version.VERSION` (`main_window.title` i18n now carries a `{version}` placeholder in all 16 locales; `MainWindow._title_text`). (7) **Lucky Patcher window icon** — new `ui/app_icon.py` draws the green clover mark at runtime with QPainter (no binary asset), applied via `setWindowIcon` on the main window (and retranslate). (8) **Downloaded-APK icons in the analyzer** — `apk_downloader.download_icon()` fetches the store icon alongside the APK (size-capped, SSRF-checked, best-effort); `AppController` threads the icon path through `load_apk`/`_analyze_worker` into the summary, and `APKDetailWidget._make_icon_label` renders the real `QPixmap` in the header (falls back to the generic 📱 when absent). 3 new i18n keys (`run_gui.update_{now,applied,nochange}`) × 16 locales (831 keys, `i18n_sync check` OK); ruff clean; +tests across all eight parts.
- feat(pass4): push every limit/blocklist/native path to its technical maximum and add a one-command ship gate (research-backed, honest scope). (A) **Limit detection maxed** — `scanner/checks/integrity_limit_check.py` now flags the full server/native family the client cannot satisfy: Standard Integrity, Play Integrity, SafetyNet/Play Protect, server-managed LVL (`ServerManagedPolicy`), a server receipt/entitlement verifier (SSV heuristic), app-update / in-app-update pinning, asset-delivery, and the native PairIP VM (`libpairipcore.so`). Each finding carries `severity` (`"hard"` = server/native authoritative, `"soft"` = heuristic); when ≥2 families co-occur the check appends one `limit_defense_in_depth` aggregation, and `limitations_to_json(findings)` renders them for CI/telemetry. The detail page shows `[HARD]`/`[SOFT]` badges (`APKDetailWidget._add_limitations_warning`). Still Report+Warn, non-blocking — limits never gate. `_ANALYZER_CACHE_VERSION` 17→18. (B) **MAX `assets/AdsBlockList.txt`** — 202 `[HTTP]` + 120 `[ALL_STRINGS]` + 151 hosts (added first-party/CNAME fragments + ~28 SSPs). `ads_blocklist` gains `apex_of()`, `_section_hosts(include_apex=)` and `validate_blocklist(include_apex=)`; `hosts_blocker` collapses to the registrable apex by default (`include_apex=False` class flag to widen); new `tools/scripts/blocklist_refresh.py` diffs the shipped list against upstream EasyList/AdGuard (read-only). (C) **Version-aware targeting** — `BasePatcher.patch_files` emits an actionable `[i] [label] target not found — app may have renamed/obfuscated…` hint when `matched==0` & `scanned>0`; the watermark records a version fingerprint (`package`, `version_code`, `version_name`, `analyzer_version`) so a future run can tell "renamed" from "new app version" (`Watermarker.add_watermark`; `analyzer.get_summary` adds `version_code`). (D) **Native PairIP ARM32/x86 + dry-run** — `pairip_native_patcher.py` now handles 32-bit ELF too: ARM32 (`EM_ARM`, Thumb `movs r0,#1;bx lr` vs ARM `mov r0,#1;bx lr` chosen by the symbol's Thumb bit) and x86 32-bit (`EM_386`) alongside ARM64/x86-64. `LP_PAIRIP_NATIVE=2` = **dry-run** (report, write nothing); `LP_PAIRIP_SYMBOL_RE` overrides the check-name regex for research. Still experimental/off by default, no server-attestation claim. (E) **Ship gate** — new `tools/scripts/ci_gate.py` runs ruff + i18n_sync + blocklist_check as hard gates and mypy + pytest as soft (`--strict` promotes, `--fast` skips pytest). No new i18n keys (literal `[HARD]`/`[SOFT]` badges) — 16 locales × 828 keys, `i18n_sync check` OK. +26 tests (limit JSON/severity/defense-in-depth, apex collapsing, blocklist_refresh helpers, watermark fingerprint, matched-0 hint, ARM32/x86 native PairIP + dry-run + symbol-regex); suite 2556 passed, 8 skipped (the font-less `test_no_overflow_at_1280` remains pre-existing noise); ruff clean.
- feat(limits): surface server/native integrity limits as **Report+Warn, non-blocking** cautions and max out the ads blocklist (+ future-model playbook). (A) **Limit detection** — new `scanner/checks/integrity_limit_check.py` flags the checks client-side patching *cannot* satisfy: Play Integrity (`play/core/integrity`, `IntegrityManager`, …), server-managed LVL (`ServerManagedPolicy`), a server receipt/entitlement verifier (SSV heuristic), and the native PairIP VM (`libpairipcore.so`, skipped when a PairIP finding already exists). Each emits an `orange`, `action None` finding **and** a human-readable `limitations` string; the list flows `analyzer.limitations` (reconstructed from `limit_*` findings on cache hits) → `main.py` → `execute_modes(limitations=…)` → `process_mode` result + `[i] [limit]` logs, and renders in a dedicated non-blocking box on the detail page (`APKDetailWidget._add_limitations_warning`). The pipeline still runs every selected patch — limits never gate. `_ANALYZER_CACHE_VERSION` 16→17. (B) **MAX `assets/AdsBlockList.txt`** — rebuilt from 2026 sources (AdMob/Ad Manager mediation, TopOn/TradPlus/Pangle, AppLovin MAX, Unity, ironSource/LevelPlay, Mintegral, Vungle/Liftoff, Moloco, myTarget, DT Exchange/Fyber, Equativ, BidMachine, PubMatic, OpenX, Magnite, Criteo, Ogury, Kidoz, Appnext, Vpon/Zucks/maio/LY, trackers) into 160 `[HTTP]` URL fragments + 91 `[ALL_STRINGS]` literals (122 valid hosts). New `patcher.ads_blocklist.validate_blocklist()` + `tools/scripts/blocklist_check.py` CLI (exit 1 on duplicate/whitespace/malformed-host; CI-safe); `hosts_blocker` now imports the shared `_DOMAIN_RE`. (C) **`UPDATES.md`** — future-model maintenance playbook: acknowledgement workflow, quarterly research cadence + 2026 source list, per-area recipes (limits/blocklist/native-PairIP/coverage), an honest-limits ledger, and the ship gate. (D) **Coverage logs** — `BasePatcher.patch_files` now logs `Patched N/M matched in K files`; `matched==0` with `scanned>0` is the version-aware "app changed/obfuscated" signal (distinct from a silent no-op on readable code). **Experimental native PairIP** — new `patcher/pairip_native_patcher.py`, gated behind `LP_PAIRIP_NATIVE=1`, `.so.orig` backup, idempotent: enumerates `.dynsym` and patches only exported check-like symbols to `return true`, else leaves the lib untouched (no server-attestation claim); invoked by `PairIPPatcher` after the static tier. 2 new i18n keys (`detail.limitations_title`, `detail.limitations_note`) × 16 locales (827 keys, `i18n_sync check` OK). +21 tests (synthetic-ELF native PairIP, blocklist validator, matched-count logs); suite 2530 passed, 8 skipped (the font-less `test_no_overflow_at_1280` remains pre-existing noise); ruff clean.
- feat(modes): enchant the ORIGINAL Lucky Patcher patchers to their limit (research-backed, honest scope). (1) **PairIP** — brand-new `pairip:bypass` mode (`PairIPPatcher`, static tier) for Google's Automatic Integrity Protection: manifest pass removes `com.pairip.licensecheck.LicenseActivity`, the `…LicenseContentProvider` provider (name or `<pkg>.…` authority) and the `com.android.vending.CHECK_LICENSE` permission; smali pass forces `LicenseContentProvider.onCreate()Z -> true` and `LicenseClient.checkLicense(...)V -> void` via the shared `smali_transforms` (abstract/native/annotated skipped, idempotent). Honest limit (tooltip + docstring): the native `libpairipcore.so` VM + `com.pairip.SignatureCheck` and server-side attestation are **out of scope**. (2) **License/LVL** — `LicensePatcher` gains a class-hinted validator pass (`com.google.android.vending.licensing` `allowAccess`/`verify -> true`, `checkAccess`/`processServerResponse -> void`; `com.amazon.venezia.verify -> true`) that survives name obfuscation and never cross-patches. (3) **Ads** — `ads:init_bypass` adds per-format readiness probes (`isAdReady`/`isReady`/`isLoaded`/`hasAd -> true` for ironSource/LevelPlay, AppLovin MAX, Unity, Vungle, Pangle, Mintegral, Chartboost, MoPub) + show no-ops so apps don't stall; `ad_remover.patch()` is no longer a no-op (default AdActivity list: AdMob/Meta/AppLovin/Unity/ironSource/Vungle/Pangle/Chartboost/AdColony/MoPub/InMobi, paired-tag aware); `ads_blocklist` widens `OFFLINE_METHODS` + default domains. (4) **hosts_blocker** bug fix — parses the LP `[HTTP]`/`[ALL_STRINGS]` sections and emits only valid hostnames (no more `0.0.0.0 [HTTP]` / `/ads` lines). (5) **Registry/tree reconciliation** — `license:dex`/`license:reverse`/`ads:remove`/`ads:links` tree leaves now resolve in `MODE_MAP` (were silent no-ops); `signature:fake_archive` surfaced as an Original-tree leaf and given the `.annotation` skip its siblings have; `iap_dex` adds `queryPurchasesAsync`/`getBillingConfigAsync`. PairIP is serialized in `manifest_group`. 3 new i18n keys × 16 locales (826 keys, `i18n_sync check` OK). +23 tests; suite 2509 passed, 8 skipped; ruff + mypy clean.
- feat(modes): push the custom patchers to their limit (research-backed, honest scope). `smali_transforms` gains typed early-returns (`true` / `chain` / `empty_array`) and a per-overload return-type filter (`neutralize_typed` / `method_pattern(ret=...)`). (A) `net:ssl_pinning` now also covers HostnameVerifier.verify -> true (OkHttp + javax.net.ssl + GMS ads), X509TrustManagerExtensions.checkServerTrusted (3-arg) -> input chain, Conscrypt TrustManagerImpl.verifyChain -> input chain (also defeats NSC pin-sets), OkHttp v2 `com.squareup.okhttp` + v4 `check$okhttp`, TrustKit, getAcceptedIssuers -> empty array, plus a structural fallback for R8-obfuscated OkHttp. (B) `native:ssl_unpin` is now a real per-ABI ELF patcher (was a no-op stub): locates BoringSSL `ssl_crypto_x509_session_verify_cert_chain` via the `ssl_client`/`ssl_server` string xrefs (ARM64 adrp+add, x86-64 lea rip-rel) and overwrites the prologue with `return true` (`movz w0,#1;ret` / `mov eax,1;ret`), with `.so.orig` backup and idempotency; honest scope = standard BoringSSL/Flutter/NDK only. (C) `privacy:trackers` expanded from 5 to ~24 SDKs (Amplitude, Segment, Sentry, Bugsnag, Instabug, Rollbar, Embrace, App Center, ACRA, HockeyApp, Raygun, Tencent Bugly, Datadog, New Relic, TikTok/ByteDance, Facebook, GA/TagManager). (D) `anti:analysis` now covers the full RootBeer method set (isRootedWith(out)BusyBoxCheck, detectTestKeys, checkForRWPaths, checkForDangerousProps, checkForMagiskBinary, detectRootCloakingApps, checkForRootNative, ...) + emulator helpers. (E) `ui:force_update` adds Google Play in-app updates; `ui:rating_prompt` adds Appirater / RateThisApp / SmartRating. `native_ssl_unpin` i18n restrung (no longer "not implemented") in all 16 locales (823 keys, `i18n_sync check` OK). +31 tests (synthetic ARM64/x86-64 ELF for native); suite 2486 passed, 8 skipped; ruff + mypy clean.
- feat(ui): organize `RebuildTreeDialog` into two top-level sections — **📱 Original Lucky Patcher (Others)** (license / ads / iap / other) and **🛠 Custom** (every new feature, headed by the rewarded-ad leaf then the themed tweak groups) — so the home-made additions are acknowledged together. A group key of `None` renders leaves directly under a section. Removed the redundant "(Beta)" suffix from the three beta leaf labels (`ads.reward`, `tweaks.ssl_pinning`, `tweaks.anti_analysis`) since they now live under Custom. 2 new i18n keys (`rebuild_tree.section.{original,custom}`) × 16 locales; `i18n_sync check` OK. Section tests added.
- feat(ui): organize the 11 Tweaks & Network modes for browsing. (1) Split the flat "Tweaks & Network" tree group into 4 themed sub-groups — 🔒 Network & TLS, 🕵️ Privacy, 📸 Capture & UI, 🐞 Debug & Data — via a shared `TWEAKS_TREE_STRUCTURE` constant in `rebuild_tree_dialog.py`. (2) New dedicated `TweaksDialog` (`ui/tweaks_dialog.py`): a focused, categorized picker (reusing `TWEAKS_TREE_STRUCTURE`) reachable from a "🔧 More Tweaks & Network" button in both `MenuOfPatchesDialog` and `MenuOfPatchesTreeDialog` (new `open_tweaks` action, SAFE, visible in all UI modes); emits a comma-joined mode string routed through the existing `_on_rebuild_submit` pipeline path. (3) Source already sectioned by theme in `mode_registry`/`ui_mode`. 8 new i18n keys (4 group labels + menu button + 3 dialog strings) translated into all 16 locales, old `rebuild_tree.group.tweaks` removed (`i18n_sync check` OK). New `test_ui_tweaks_dialog.py` (16 tests) + wiring tests.
- feat(modes): 11 new "Tweaks & Network" patch modes, all reachable from `RebuildTreeDialog` (new group) and the CLI `--mode`/`multi:` strings. Shared `patcher/smali_transforms.py` (idempotent, conservative method neutralizer) + `patcher/manifest_flag_patcher.py` (set/remove `<application>` attrs). Modes: `net:ssl_pinning` (OkHttp `CertificatePinner` + `X509TrustManager` + WebView `onReceivedSslError` → proceed; Java layer only, no native/SSV claim), `net:cleartext`, `ui:flag_secure` (0x2000 → 0x0), `ui:force_update`, `ui:rating_prompt`, `debug:debuggable`, `backup:enable`, `anti:analysis` (root/emulator/Frida → false), `privacy:trackers` (Firebase/Crashlytics/AppsFlyer/Adjust/Mixpanel), `native:ssl_unpin` (research stub, safe no-op). Manifest editors are serialized via a `manifest_group` and added to `needs_resources`. Registered in mode_registry / lazy_loader / ui_mode (risk) and translated into all 16 locales (814 keys, `i18n_sync check` OK). 58 new tests; suite 2434 passed, 8 skipped.
- fix(ads/ui): make `ads:reward` reachable in the default GUI - add a "Rewarded ad → instant reward" button to `MenuOfPatchesDialog` (emits `ads:reward`, gated on an ads finding), an `ads:reward` leaf in `RebuildTreeDialog` (preselectable), and register the action in `core/ui_mode.py` (CAUTION). Translate the new reward keys into all 16 locales (793 total) - the initial English-only sync caused a language mismatch.
- feat(ads): new `ads:reward` mode (`AdsRewardPatcher`) - "zero-length rewarded ad, still grants the reward". Three recompile-safe tiers: Tier 1 reward-fire (self-validating - derives the listener register from the real `show(...)` signature and only emits an `invoke` the listener interface actually declares, with a constructable reward `.class`; AdMob + AppLovin MAX modeled), Tier 2 ready/load shaping across 10+ SDKs, Tier 3 app-level completion heuristic (boolean-only, ad-package-scoped). Wired through mode_registry / lazy_loader / output_namer (`Reward-Grant`) / ads dialog / patches tree / MCP. Documented limit: cannot beat server-side verification (AdMob SSV / RevenueCat / ironSource S2S).
- feat(branding): mark every Lucky Patcher PC build as home-made **Beta** - `build_output_filename(..., origin="homebrew")` appends `[Beta]` before `.apk`, the detail page shows a colored "Beta, not from real LuckyPatcher" caption on patched builds, and the watermark records `origin:"homebrew-beta"`.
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