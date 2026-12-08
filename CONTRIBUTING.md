# CONTRIBUTING.md — Lucky Patcher PC

Welcome. Lucky Patcher PC is an unofficial native-PC adaptation of Lucky Patcher
for education and reverse-engineering research. All contributions should respect
the **honest degradation contract**: never fake success, and never claim to
bypass server-side integrity, attestation, or DRM.

## Getting started

```bat
# Windows
uv venv --python 3.11 --seed
uv pip install -r requirements.txt
uv pip install pytest pytest-cov pytest-timeout pytest-qt black ruff mypy pip-audit
python tools/scripts/fetch_tools.py          # fetch Java tools (adb optional)
python tools/scripts/fetch_tools.py --all     # + bundletool
```

Run the GUI:

```bat
python src/run_gui.py
```

Run the CLI (headless):

```bat
python src/main.py <apk> --mode <mode>
```

## One-command ship gate

Before opening a PR, run:

```bat
python tools/scripts/ci_gate.py          # hard gates + soft report
python tools/scripts/ci_gate.py --strict # soft checks (mypy/pytest) fatal
python tools/scripts/ci_gate.py --fast   # skip the slow pytest run
```

Hard gates: `ruff`, `i18n_sync check`, `blocklist_check check`,
`audit_security.py`, `audit_quality.py`. Soft: `mypy`, `pytest`.

## Code style

* `ruff check src` must be clean (target py311, line length 88, E501 ignored).
* Import order: stdlib → third-party → local, all at the top of the file
  (no E402).
* Prefer `logging` over `print` in library code; `print` is allowed in CLI
  entry files (`main.py`, `run_gui.py`, `gui.py`, `transfer.py` progress bars).

## Adding a new language (i18n)

```bat
python tools/scripts/i18n_sync.py add <code> --name <English name> --native <native name>
```

This adds `<code>.json` to `assets/i18n/` and registers it in `languages.json`.
All 16 locales must stay at key parity (`i18n_sync.py check` enforces this).

## ADB device features — Known Issue #1

All `src/adb/` modules are import-verified only, **never tested on a real
device**. To help close Known Issue #1:

1. Obtain an Android device/emulator with `adb` in PATH and `adb devices`
   showing a device.
2. Exercise each ADB module end-to-end (connect → install → pull/push → shell
   → reboot).
3. Flip that module's `REAL_DEVICE_TESTED = False` → `True` and add the
   corresponding device-gated test under `src/tests/`.
4. Update HANDOFF.md (Known Issue #1 table) when flipping to `True`.

Until then, ADB features degrade honestly (Report+Warn) when no device is
reachable — they never fake success.

## Committing

* Keep the working tree clean on `main`.
* Version is single source of truth in `src/core/version.py` (mirrored in
  `pyproject.toml`). Bump it only for a real release; CI auto-creates the
  GitHub release and tag (idempotent: skips if the tag already exists).
* Signing keys (`tools/keys/`) and Java tool JARs (`tools/bin/`) are
  git-ignored — never commit them.

## Conduct

This project is for research and education on devices you own. Do not submit
patches or issues seeking server-side attestation, DRM, or Play Integrity
bypass — those are explicitly out of scope.
