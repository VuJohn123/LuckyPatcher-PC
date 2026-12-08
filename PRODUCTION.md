# PRODUCTION.md — Lucky Patcher PC

Operational and support reference for running, extending, and shipping this
project. This document is the honest source of truth about **what works, what
degrades, and what is not supported**. It is for education and
reverse-engineering research only; the project is not affiliated with ChelpuS.

---

## 1. Supported platforms

| Platform | Status | Notes |
| --- | --- | --- |
| Windows 10/11 | **Primary** | `Run.bat` auto-bootstraps `.venv` and falls back to system Python. |
| Linux (x86_64) | Supported | Use the manual `uv venv` setup; `adb` binary is fetched for Linux. |
| macOS (x86_64/arm64) | Supported | Same as Linux; `adb` fetched for Darwin. |

- **Python 3.11–3.12** required.
- **Java 8+** required (apktool / signing).
- The CLI and MCP server are **headless** (no PyQt6/Qt import) and share the
  exact same pipeline code path as the GUI.

## 2. Tools & first-run bootstrap

- Java tools (apktool, smali, baksmali, uber-apk-signer, bundletool) are **not
  bundled**. They are fetched on first run or via
  `python tools/scripts/fetch_tools.py`.
- `adb` (Google platform-tools) is fetched for the current OS and extracted into
  `tools/bin` (`--no-adb` to skip). It is **optional** — only device features
  need it.
- Signing keys live in `tools/keys/`.
- Tool versions are detected from `--version` output or filename; the in-app
  **Tools** page can check for and apply updates (also exposed over MCP as
  `check_tool_updates` / `apply_tool_updates`).

## 3. Honest degradation contract (important)

Device/root/server-bound features **never fake success**. When a check cannot be
satisfied client-side (server-side integrity, Play Integrity/attestation, root
checks, modded Play Store, Xposed, SuperSU, native packers), the pipeline emits a
**Report + Warn** (non-blocking) and continues. Limits and patch conflicts are
**advisory** — they never gate the build.

**This project does not bypass server-side integrity, hardware attestation, or
DRM.** Claims to the contrary are out of scope and unsupported.

Client-side self-check modes (`integrity:disable_crc`, `anti:analysis`,
`sig_integrity`, `net:offline`, `privacy:strip_dangerous_perms`) are **static,
best-effort** smali/manifest edits. They defeat only the app's own local checks;
native detection, server verdicts and hardware attestation remain out of scope.

## 4. GDA — optional, unsupported, not bundled

`src/scanner/gda_analyzer.py` can drive a user-supplied `tools/GDA.exe`
([GDA](https://github.com/charles2gan/GDA-android-reversing-Tool), a C++ Dalvik
decompiler). Stance:

- **OFF by default.** `pipeline.use_gda: auto` resolves to off; the adaptive
  tuner never enables it.
- **Not bundled, not auto-downloaded.** GDA is not freely redistributable — you
  must supply your own licensed copy.
- **Windows-only `.exe`;** unsupported on Linux/macOS and in CI.
- **Bring-your-own, unsupported.** The regex-scraping of GDA's report is best
  effort and may break across GDA versions.

Do not rely on GDA for production results; use apktool + smali + the built-in
rule-based analyzer.

## 5. MCP server

- Launch headless: `python -m src.mcp` (or the `lp-pc-mcp` console script).
- The GUI starts it silently in the background (no console window).
- **Parity:** MCP exposes the full GUI patch-mode set via `patch_apk`
  (every mode in `core/mode_registry.py` + `core/lazy_loader.py`), plus
  `analyze_apk`, `rebuild_apk`, `install_apk`, `download_custom_patch`,
  `list_devices`, `get_device_info`, `execute_adb_shell`, `manage_patches`,
  `system_tool`, `check_tool_updates`, `apply_tool_updates`.
  Parity is enforced by `src/tests/test_mcp_parity.py`.
- Parameterised modes (e.g. `resign:change_name`) use pipeline defaults when no
  extra arguments are supplied.

## 6. AIDL proxy vs IAP HTTP proxy

Two distinct IAP mechanisms — pick one, not both:

- **`aidl_proxy` mode (AIDL service):** `main._generate_aidl_proxy_if_needed`
  generates a fake `BillingService` package; `AIDLProxyPatcher` injects it into
  the target app's `smali/` + manifest `<service>`. The generated `smali` subdir
  is registered via `pipeline_executor.set_aidl_proxy_dir` so it is actually
  injected (see `test_aidl_proxy_e2e.py`).
- **`iap:proxy` / `iap_proxy` mode (HTTP proxy):** runs a local HTTP proxy
  server and redirects the device to it.

Both target test devices only.

## 7. Configuration

- `config/default.yaml`, resolved with 6-layer precedence:
  **CLI > env (`LP_*`) > preset > user YAML > default > auto-tune.**
- The in-app Settings page edits config values (including nested keys) and
  persists to `config/default.yaml` (backup at `default.yaml.bak`).
- `updater.update_url` drives the in-app update check.

## 8. Release & versioning

- Single source of truth for the version: `src/core/version.py`.
- `version.json` mirrors it for the updater; `assets/i18n/*/sidebar.version`
  shows it in the UI.
- CI publishes a source `.zip` release on each version bump.
- Keep `tools/.update_cache.json` untracked.

## 9. CI gate

Run before shipping:

```bat
python tools\scripts\ci_gate.py --fast
```

Hard gates: `ruff`, i18n parity (`i18n_sync check`), blocklist (`blocklist_check
check`), secret/unsafe-pattern scan (`audit_security.py`), code-quality scan
(`audit_quality.py`). Soft: `mypy`, `pytest`. Full test suite: `pytest src/tests`.
Coverage gate: `tools/scripts/coverage_gate.py` (default threshold 70%; current
baseline on `main` is ~84% across `src/`).

CI (`.github/workflows/ci.yml`) runs the same hard gates on Windows plus a
reported (non-fatal) `pip-audit` dependency-vulnerability scan, and auto-creates
an idempotent GitHub release on every version bump pushed to `main`.

## 10. Security notes

- No server-side integrity / attestation / DRM bypass.
- External tool downloads are validated (ZIP magic, size) before use.
- Device operations degrade honestly; failures are reported with guidance.
- For test devices and research only.

## 11. Local deployment quickstart

_Environment, install, run, verify, and rollback — merged from the former
`DEPLOYMENT.md`._

**Environments**

- Python 3.11 (`.venv` via uv), Java 8+, Windows 10/11.
- Tools: `tools/bin/*.jar`, `tools/keys/*.pk8/.x509.pem` (git-ignored). JARs are
  fetched by `tools/scripts/fetch_tools.py` (called from
  `tools/scripts/setup.ps1`); GDA is optional/proprietary.

**Install**

```bat
uv venv --python 3.11 --seed
uv pip install -r requirements.txt
```

**Run**

- GUI: `python src/run_gui.py` (or `Run.bat`)
- CLI: `python src/main.py <apk> --mode <mode>`

**Verify**

```bat
.venv\Scripts\python.exe -m pytest src/tests -q
.venv\Scripts\python.exe -m ruff check src
.venv\Scripts\python.exe -m mypy src --ignore-missing-imports
```

**Rollback**

`git revert <commit>` then re-run install. Workspace/output is disposable
(`workspace/` git-ignored).