# LuckyPatcher-PC (Lucky Patcher PC)

Unofficial native-PC adaptation of **Lucky Patcher** — a static APK patcher that runs
directly on Windows/Linux/macOS with **no Android emulator**. Built for education and
reverse-engineering research. Not affiliated with ChelpuS.

- **Deep analysis** — license, ads, in-app purchases, root/LP detection, packer/protector
  (with readability fusion), native `.so` triage, signature/integrity, dangerous permissions.
- **Real patching** — multi-mode pipeline (license / ads / IAP / signature / resign / clone …)
  with smali, hex-pattern and proxy backends, then re-sign and repack.
- **Full GUI** — 16 languages, progressive UI modes, resizable log, drag-and-drop, Toolbox,
  per-app backup/reinstall, opt-in LP-exact colors.
- **Honest degradation** — device/root-bound features (modded Play Store, Xposed, SuperSU…)
  report failure with guidance instead of faking success.

## Requirements

- Python **3.11–3.12**
- **Java 8+** (apktool / signing)
- `adb` optional (device features only) — fetched automatically by `fetch_tools.py`
  (Google platform-tools for your OS); skip with `--no-adb`
- Java tools are **not bundled** — fetched on first run (or `python tools/scripts/fetch_tools.py`); signing keys live in `tools/keys/`

## Setup

On **Windows**, just double-click **`Run.bat`** — on a fresh machine it creates the
`.venv` (via `uv` if present, else `python -m venv`), installs `requirements.txt`,
and falls back to the system Python if it can't, so the GUI still launches.
`StartVenv.cmd` does the same bootstrap and leaves you in an activated shell.

On **Linux/macOS** (or to manage the env manually):

```bash
uv venv --python 3.11 --seed
uv pip install -r requirements.txt
uv pip install pytest pytest-cov pytest-timeout pytest-qt
python tools/scripts/fetch_tools.py
```

## Usage

```bat
Run.bat                 Launch the GUI (auto-bootstraps .venv on first run)
Run.bat test            Run the test suite (pytest + coverage)
Run.bat cli app.apk --mode license:auto,iap:dex --verbose
Run.bat e2e             Run tools/scripts/e2e_test.py <apk>
```

Direct CLI:

```bat
python src/main.py <apk> [options]
```

The CLI is fully **headless** (no PyQt6/Qt import) and is the same code path the
MCP server uses. Launch the AI-agent server headlessly with `python -m src.mcp`
(or the `lp-pc-mcp` console script); tool calls such as `analyze_apk`,
`patch_apk`, and `list_devices` work without the GUI.

| Option | Description |
| --- | --- |
| `--mode <modes>` | Comma-separated modes (default `all`). e.g. `license:auto,iap:dex` |
| `--key-type <t>` | `testkey` (default) \| `platform` \| `media` \| `shared` |
| `--config <file>` | YAML config override |
| `--custom-patch <file>` | Apply a `.txt` / `.lpzip` patch |
| `--clone-package`, `--forced-package-id` | Clone / resign targeting |
| `--fast` / `--no-fast` | Fast (regex) vs. thorough scan |
| `--gda` | GDA-based analysis |
| `--apktool-jobs`, `--apktool-memory` | apktool tuning |
| `--clean` | Clean workspace before run |
| `--force-reanalyze` | Ignore analysis cache |
| `--unpack` / `--no-unpack` | Force / disable runtime unpack of encrypted packers (PairIP/Tencent/360) |
| `--unpack-device <serial>` | Device serial for the Frida unpacker (default: auto) |
| `--no-tune`, `--no-safety` | Disable auto-tune / safety guard |
| `-v`, `--verbose` | Verbose logging |

### Modes

`license:*` · `ads:*` · `iap:*` · `signature:*` · `resign:*` · `perms:change` ·
`privacy:strip_dangerous_perms` · `backup` · `clone` · `gms_spoof` · `event_logger` ·
`hosts_block` · `fake_pkg` · `install_dir` · `modded_play` · `net:ssl_pinning` ·
`net:cleartext` · `net:offline` · `ui:flag_secure` · `ui:force_update` ·
`ui:rating_prompt` · `debug:debuggable` · `backup:enable` · `anti:analysis` ·
`privacy:trackers` · `integrity:disable_crc`. Full map:
[`src/core/mode_registry.py`](src/core/mode_registry.py).

### Configuration

`config/default.yaml`, resolved with 6-layer precedence:
**CLI > env (`LP_*`) > preset > user YAML > default > auto-tune.**

## Project layout

```
src/
  main.py / run_gui.py     CLI + GUI entry points
  core/                    config, i18n, mode registry, pipeline, device bridge …
  scanner/                 deep APK analysis (checks/, dex index, GDA)
  patcher/                 patch backends (license, ads, iap, signature, clone …)
  unpacker/                runtime dex dump + repack for encrypted packers
  adb/                     device orchestration (root, odex, play store, xposed)
  ui/                      PyQt6 widgets, dialogs, Toolbox
  mcp/ plugins/ watchers/  MCP server, plugin system, inbox watcher
  pipelines/               one-click backup, smart IAP
assets/i18n/               16 language files + languages.json registry
tools/                     downloaded binaries + keys
```

## Test / Lint

```bat
python tools/scripts/ci_gate.py          # hard + soft gates (--fast skips pytest)
pytest -v                 src/tests
ruff check src
mypy src --ignore-missing-imports
python tools/scripts/i18n_sync.py check
python tools/scripts/blocklist_check.py check
python tools/scripts/audit_security.py
python tools/scripts/audit_quality.py
python tools/scripts/coverage_gate.py    # coverage gate
```

## Docs

- `PRODUCTION.md` — operational reference, honest-degradation contract, CI gate, release/versioning
- `SECURITY.md` — scope, ADB not-tested status (Known Issue #1), supply chain & signing, audits
- `CONTRIBUTING.md` — getting started, ship gate, i18n, ADB device-feature contribution
- `HANDOFF.md` — canonical architecture reference
- `CHANGELOG.md` — per-version change log
- `KNOW.md` — deep reference on LP mechanics, packer detection, pipeline internals

## Disclaimer

Use responsibly, on software you own or are authorized to analyze. Static patching only —
patched apps may need reinstall and data loss is possible.