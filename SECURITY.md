# SECURITY.md — Lucky Patcher PC

## Scope & honest stance

Lucky Patcher PC is an **unofficial native-PC adaptation of Lucky Patcher** for
education and reverse-engineering research. It is **not affiliated with ChelpuS**.

This project **does not** bypass server-side integrity, hardware attestation, or
DRM. Device/root/server-bound features (modded Play Store, Xposed, SuperSU,
signature spoofing against server-verified receipts, etc.) **degrade honestly**:
when a check cannot be satisfied client-side, the pipeline reports + warns and
continues — it never fakes success.

Client-side self-check modes (`integrity:disable_crc`, `anti:analysis`,
`sig_integrity`, `net:offline`, `privacy:strip_dangerous_perms`) are static,
best-effort smali/manifest edits. They defeat only the app's own local checks;
native detection, server verdicts and hardware attestation remain out of scope.

## ADB device features — NOT tested on real devices (Known Issue #1)

All modules in `src/adb/` (device, orchestrator, commands, shell, transfer,
odex, patch_to_android, play_store, bootlist, widgets, lpzip, xposed) are
**import-verified only**. They have never been exercised against a real Android
device (none is available in CI or the dev environment).

Every ADB module carries:

* a module-level `REAL_DEVICE_TESTED = False` flag, and
* a prominent "⚠ Device testing status: NOT TESTED" docstring section.

Flip `REAL_DEVICE_TESTED` to `True` only after end-to-end exercise
(connect/install/pull/push/shell) on a real Android device, and add
device-gated tests. Until then, ADB features report failure honestly when no
device is reachable.

## Supply chain & signing

* **Java tools are not bundled.** apktool, smali, baksmali, uber-apk-signer
  (and optional bundletool, adb) are fetched on first run via
  `tools/scripts/fetch_tools.py` from official GitHub/Bitbucket releases.
  Downloads are validated (ZIP magic + min size) and installed atomically
  (`.part` → `os.replace()`).
* **Signing keys** (`testkey`, `platform`, `media`, `shared`) live in
  `tools/keys/` and are **git-ignored**. They are real AOSP 2048-bit RSA key
  pairs from LP-DeCodes; their `.pk8` public keys match the `.x509.pem` certs.
  Signing prefers `apksigner` → `uber-apk-signer` → `jarsigner`.
* GDA (proprietary Dalvik decompiler) is **never downloaded**; it is optional,
  bring-your-own, and OFF by default.

## Security audits (run before shipping)

Run `python tools/scripts/ci_gate.py` (or `--strict` to gate the soft checks):

| Gate | Tool | Fatal? |
|------|------|--------|
| Lint | `ruff check src` | Yes |
| i18n parity | `tools/scripts/i18n_sync.py check` | Yes |
| Ads blocklist hygiene | `tools/scripts/blocklist_check.py check` | Yes |
| Secret / unsafe-pattern scan | `tools/scripts/audit_security.py` | Yes |
| Code-quality scan (TODO/stubs/print-spam) | `tools/scripts/audit_quality.py` | Yes |
| Types | `mypy src` | No (soft; pre-existing errors in untouched UI) |
| Tests | `pytest -q` | No (soft; one pre-existing font-less UI test noise) |

`audit_security.py` scans `src/` for hardcoded secrets, `eval`/`exec`,
`shell=True`, unsafe `yaml.load`, `pickle.load`, SQL-ish f-strings, and
insecure `tempfile.mktemp()`. `audit_quality.py` scans for TODO/FIXME/XXX,
bare `except:`, `print` spam, and `NotImplementedError` stubs.

`pip-audit` is available as a dev dependency for dependency-vulnerability
scanning (`python -m pip audit`); it needs network access to the vulnerability
database and is reported (not fatal) in CI.

## Signing-key handling

`tools/keys/` is git-ignored. Do not commit private keys. On a fresh machine
the keys must be provisioned out-of-band (they ship with the real Lucky Patcher
/ LP-DeCodes keystore material). The pipeline fails with an actionable message
if signing keys are missing.

## Vulnerability reporting

This is a research project with no dedicated security team. If you find a
security issue, open a public issue describing the finding and its reproduction
steps. Do **not** submit working exploits for server-side attestation or DRM
bypass — those are out of scope and will not be implemented.

## For test devices only

All patching features are intended for **test devices and research only**, on
apps you own or have explicit permission to analyze. Do not use against
services you do not own.
