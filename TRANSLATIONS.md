# TRANSLATIONS.md — contributing a locale

Lucky Patcher PC ships **16 locales** today (en, vi, zh, ru, es, pt, tr, id, fr,
de, it, ja, ko, ar, hi, th) with **850 keys** each. `en` is the source of truth.
This is a **long-horizon** effort to cover all popular languages; locales are
added in small batches (3–5 per PR), each with **real translations**.

## Rules (enforced by `i18n_sync check`)

1. **Per-locale, not English-synced.** Every locale must be translated on its
   own. Copying `en` verbatim is not a translation and is not acceptable for a
   shipped locale.
2. **Key parity.** All locales have exactly the same key set as `en` (no missing,
   no extra).
3. **Placeholder / HTML-tag parity.** `{count}`, `{tool}`, `<b>…</b>` etc. must
   match `en` exactly — the check fails otherwise.
4. **Formatting.** Round-trips through `json.dumps(indent=2, ensure_ascii=False)`
   with a trailing newline.
5. **RTL.** Right-to-left locales (`ar`, and future `he`, `ur`, `fa`) must be
   registered with `"rtl": true` in `languages.json`.

## Adding a locale

```bat
REM 1. Scaffold from en (copies en.json as a starting point) and register it:
python tools\scripts\i18n_sync.py add <code> --name "<English name>" --native "<Native name>" [--rtl]

REM 2. Translate every value in assets\i18n\<code>.json (do NOT leave English).

REM 3. Validate parity + coverage:
python tools\scripts\i18n_sync.py check
```

Coverage below 100% is reported as a warning (untranslated keys fall back to
English at runtime); it does not fail the gate, but a shipped locale should be
fully translated.

## Target languages (long-horizon backlog)

Add 3–5 per PR. Suggested order by speaker population / product relevance:

| Batch | Codes | Notes |
| --- | --- | --- |
| 1 | `pl`, `nl`, `uk`, `he`, `fil` | `he` is RTL |
| 2 | `bn`, `ur`, `fa`, `ta`, `te` | `ur`, `fa` are RTL |
| 3 | `ms`, `sw`, `am`, `ro`, `hu` | |
| 4 | `cs`, `el`, `sv`, `da`, `no` | |
| 5 | `fi`, `kn`, `ml`, `mr`, `gu` | |

## RTL checklist

- Register with `--rtl`.
- Mirror layout in the GUI (deferred to a GUI pass; data-level RTL is covered by
  `src/tests/test_i18n_languages.py`).
- Verify no hard-coded left/right padding in new strings.