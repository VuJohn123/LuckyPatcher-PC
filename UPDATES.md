# UPDATES.md — Future-Model Maintenance Playbook

This document is the operating manual for keeping the Lucky Patcher-PC suite at
the technical limit as the Android / ad / anti-tamper landscape shifts. It is
written for **whoever (human or model) picks this up next** — it assumes no
memory of the current conversation and points at the canonical files.

> **The one rule:** every change is **research-backed** and **honest about
> limits**. We never claim a server-side / SSV / attestation bypass. Limits are
> **Report + Warn, non-blocking** — they never gate the pipeline.

---

## 0. Start here (canonical state)

| What | File |
|---|---|
| What changed & why | `CHANGELOG.md` (top = newest) |
| Current handoff snapshot | `HANDOFF.md` |
| Deep research notes | `KNOW.md` (research appendix §19) |
| Runtime limit detection | `src/scanner/checks/integrity_limit_check.py` |
| Ads blocklist (maxed) | `assets/AdsBlockList.txt` |
| Blocklist validator | `tools/scripts/blocklist_check.py` |
| Native PairIP (experimental) | `src/patcher/pairip_native_patcher.py` |

Before touching anything, run the full gate (see §5) so you know the baseline
is green.

---

## 1. The acknowledgement workflow (how to land a change)

1. **Research first.** Find a 2026-grade source (see §2). Record the source in
   the commit message / CHANGELOG line. No source ⇒ no change.
2. **Write the honest limit.** For every new capability, add one sentence to the
   patcher docstring, the UI tooltip, and the CHANGELOG: what it *cannot* do
   (server-side, native VM, SSV, attestation).
3. **Implement conservatively.** Reuse the shared helpers; never blind-overwrite
   bytes; keep everything idempotent (a second run patches 0 files).
4. **Test with synthetic fixtures.** Native/ELF work is validated on synthetic
   fixtures (`test_native_ssl_patcher.py`, `test_pairip_native_patcher.py`).
   No real APK is required.
5. **i18n parity.** Any new user-facing string is translated into **all 16
   locales** (per-locale, not English-synced). Then `i18n_sync.py check` must
   pass.
6. **Gate green** (§5), then update `CHANGELOG.md` + `HANDOFF.md`, commit, push.

---

## 2. Research cadence & sources

Re-research **quarterly**, and whenever a major SDK ships a breaking change.
Primary sources (all 2026-current):

- **Ads / mediation:** Google AdMob & Ad Manager mediation lists, TopOn / TradPlus
  / Pangle mediation docs, AppLovin MAX, Unity Ads, ironSource/LevelPlay,
  Mintegral, Vungle/Liftoff, Moloco, myTarget (VK), DT Exchange/Fyber, Equativ,
  BidMachine, PubMatic, OpenX, Magnite, Criteo, Ogury, Kidoz, Appnext.
- **Blocklist hygiene:** EasyList, uBlock Origin filter lists, AdGuard DNS
  blocklist, LP-DeCodes.
- **Integrity / license:** Google Play Integrity API release notes, Play Billing
  Library (`BillingClient`) release notes, PairIP writeups (NVISO / reFlutter).
- **Attribution / trackers:** AppsFlyer, Adjust, Branch, Kochava, Singular,
  mParticle, Segment, Amplitude, Mixpanel.
- **App census:** AppBrain / SDKdex (which SDKs real apps ship this quarter).

When you add domains, **max out** `assets/AdsBlockList.txt` (both `[HTTP]` URL
fragments and `[ALL_STRINGS]` exact literals) and run
`python tools/scripts/blocklist_check.py check` — it fails on duplicates,
whitespace, and malformed host entries. For a quarterly refresh, run
`python tools/scripts/blocklist_refresh.py` to diff the shipped list against
upstream EasyList/AdGuard (read-only; prints new domains to consider).

---

## 3. Per-area update recipes

### A. Integrity / server-side limits (detection only — never bypass)
- File: `src/scanner/checks/integrity_limit_check.py`.
- Add new needles to the `_*_NEEDLES` groups / `_SERVER_CLASS_TOKENS` as new
  server-side verifiers appear. Keep findings `color "orange"`, `action None`,
  and set `severity` (`"hard"` = server/native authoritative, `"soft"` =
  heuristic). When ≥2 families co-occur the check appends a single
  `limit_defense_in_depth` aggregation.
- The check returns a `limitations` list that flows
  `analyzer.limitations → main.py → execute_modes(limitations=…) →
  process_mode` and renders on the detail page (`_add_limitations_warning`,
  with `[HARD]`/`[SOFT]` badges). **Never** make a limit raise or block — the
  pipeline must still run.
- `limitations_to_json(findings)` renders the limit findings for CI/telemetry.
- Bump `_ANALYZER_CACHE_VERSION` in `src/scanner/analyzer.py` whenever detection
  changes, so stale caches are invalidated.

### B. Ads blocklist
- File: `assets/AdsBlockList.txt` (+ optional `AdsBlockList_user_edit.txt`).
- Keep `[HTTP]` (URL substrings) and `[ALL_STRINGS]` (exact literals) both rich.
- Validate with `tools/scripts/blocklist_check.py check` (CI-safe, exit 1 on
  error). `hosts.lp` is derived from valid hostnames only (`hosts_blocker.py`).

### C. Native PairIP (experimental)
- File: `src/patcher/pairip_native_patcher.py`, gated by `LP_PAIRIP_NATIVE=1`.
- It enumerates `.dynsym`, patches only exports whose names look like a check,
  backs up `.so.orig`, idempotent. ABIs: ARM64, x86-64/x86, and ARM32
  (Thumb/ARM chosen by the symbol's Thumb bit). If PairIP strips symbols, it
  no-ops honestly.
- Knobs: `LP_PAIRIP_NATIVE=2` = **dry-run** (report, write nothing);
  `LP_PAIRIP_SYMBOL_RE` overrides the check-name regex for research.
- Do **not** enable it by default; do **not** claim it beats server attestation.

### D. Coverage / version-aware targeting
- Per-patcher "Patched N/M matched in K files" is emitted by
  `BasePatcher.patch_files`. `matched==0` with `scanned>0` triggers a
  "target not found — app may have renamed/obfuscated" hint (the version-aware
  signal, distinct from a silent no-op on readable code).
- The watermark records a version fingerprint (`package`, `version_code`,
  `version_name`, `analyzer_version`) so a future run can tell "renamed" from
  "new app version" (`Watermarker.add_watermark`).
- When a new app version renames/obfuscates classes, prefer **class-hinted**
  passes (see `license_check` / `pairip_patcher` targets) over global string
  matches so unrelated code is never cross-patched.
- Add synthetic fixtures for any new structural (ELF/DEX) logic.

### E. Patch-conflict rules & auto-update (pass 5)
- **Conflict rules** live in `core/patch_conflict_detector.analyze_mode_selection`
  (LP-GUI menu rules: alternative IAP methods, exclusive resign identities,
  license Auto vs Auto-Inverse, fake-archive-last, disable-verify-original-only,
  memory-prone "other" patches). They are **advisory** — `pipeline_executor`
  logs `[i] [conflict]` (hard/soft) and keeps going. When you add a new mode that
  rewrites the archive/manifest or changes the resign identity, add a rule here
  and a test; never make a conflict block the build.
- **Tool auto-update** (`tool_updater.apply_tool_update`, `LP_TOOL_AUTO_UPDATE=1`)
  downloads + atomically replaces a newer tool, keeping the old jar as `.bak`.
  Keep it opt-in and non-fatal; a failed update must leave the old tool working.
- **Self-updater** (`core/self_updater.py`) delta-applies the CI release `.zip`
  over the install root, preserving `_PROTECTED` user/machine paths and backing
  up originals under `workspace/updates/`. The *download* unit is the whole zip
  (GitHub has no per-file release URLs); only the *apply* is delta. When the
  release layout changes, update `_PROTECTED` and `_detect_strip`.
- **Release automation** (`.github/workflows/ci.yml`) is idempotent: it reads the
  version from `src/core/version.py` and only publishes when the `v<version>`
  release is new. To cut a release, bump `VERSION` (and `version.json`); a plain
  commit does not create a duplicate release.

---

## 4. Honest-limits ledger (never remove these caveats)

| Capability | Honest limit |
|---|---|
| License / LVL | Client-side allow-path only; server-managed verdict stays authoritative |
| PairIP (static) | Java + manifest tier only |
| PairIP (native, experimental) | Best-effort; symbols may be stripped; no server attestation |
| IAP emulation | Client-only; proxy SHA-1 signature is not a server secret |
| Ads block | Reduces/breaks ad delivery; cannot beat server-side ad decisions |
| Native SSL unpin | Standard BoringSSL/Flutter/NDK only; bespoke pinning out of scope |
| Self-updater | Downloads the release `.zip` (not a git clone); apply is delta, user data preserved |
| Downloaded-APK icon | Best-effort; may be absent/blank for some stores; cosmetic only |

If a change would cross one of these lines, it does not ship.

---

## 5. Ship checklist (the gate)

One command runs the whole gate (hard gates always fatal; `--strict` makes the
soft mypy/pytest checks fatal too; `--fast` skips the slow pytest):

```powershell
& "C:\Program Files\Python311\python.exe" tools\scripts\ci_gate.py
```

Or run the steps individually — **the hard gates must be green**:

```powershell
# Tests (the one font-less UI overflow test + a frida traceback are known noise)
& "C:\Program Files\Python311\python.exe" -m pytest -q

# Lint + types
ruff check src
mypy src

# i18n parity (16 locales, per-locale translated)
& "C:\Program Files\Python311\python.exe" tools\scripts\i18n_sync.py check

# Blocklist hygiene
& "C:\Program Files\Python311\python.exe" tools\scripts\blocklist_check.py check
```

> `mypy src` currently reports 8 pre-existing errors in `ui/settings_page.py`
> and `ui/rebuild_tree_dialog.py` (untouched by recent work; a newer mypy is
> stricter). They are the reason `ci_gate.py` treats mypy/pytest as *soft* by
> default — fix them when you touch those files, then `--strict` goes green.

Then:
1. Update `CHANGELOG.md` (newest on top) and `HANDOFF.md` (version, commit,
   test counts, i18n key count).
2. Commit with a research source in the message.
3. Push to `origin/main`.

> Keep `tools/.update_cache.json` untracked. GUI testing may be deferred — note
> it in the handoff rather than blocking the ship.