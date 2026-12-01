"""Translation catalog tools: validation, sync, and language scaffolding."""
from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from string import Formatter
from typing import Any

I18N_DIR = Path(__file__).resolve().parent.parent.parent / "assets" / "i18n"
SRC_DIR = Path(__file__).resolve().parent.parent
MANIFEST_NAME = "languages.json"
BASE_LANG = "en"

_CODE_RE = re.compile(r"^[a-z]{2,3}$")
_TAG_RE = re.compile(r"<\s*(/?)\s*([A-Za-z][A-Za-z0-9]*)\b[^>]*>")


class DuplicateKeyError(ValueError):
    def __init__(self, key: str, path: Path) -> None:
        super().__init__(f"{path.name}: duplicate key {key!r}")
        self.key = key
        self.path = path


@dataclass(frozen=True)
class ManifestLanguage:
    code: str
    name: str
    native_name: str
    rtl: bool = False


@dataclass(frozen=True)
class Manifest:
    default: str
    fallback: str
    languages: tuple[ManifestLanguage, ...]

    @property
    def codes(self) -> tuple[str, ...]:
        return tuple(language.code for language in self.languages)


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    coverage: dict[str, float] = field(default_factory=dict)
    key_count: int = 0
    languages: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "key_count": self.key_count,
            "languages": self.languages,
            "coverage": self.coverage,
            "errors": self.errors,
            "warnings": self.warnings,
        }


def _reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    seen: set[str] = set()
    for key, value in pairs:
        if key in seen:
            raise KeyError(key)
        seen.add(key)
        result[key] = value
    return result


def load_json(path: Path) -> Any:
    text = path.read_text(encoding="utf-8")
    try:
        return json.loads(text, object_pairs_hook=_reject_duplicates)
    except KeyError as e:
        raise DuplicateKeyError(str(e.args[0]), path) from e


def write_json(path: Path, data: Any) -> None:
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def flatten(
    data: dict[str, Any],
    prefix: str = "",
    out: dict[str, Any] | None = None,
) -> dict[str, Any]:
    result = out if out is not None else {}
    for key, value in data.items():
        name = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            flatten(value, name, result)
        else:
            result[name] = value
    return result


def merge_tree(
    base: dict[str, Any],
    locale: dict[str, Any],
    keep_extra: bool = False,
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in base.items():
        if isinstance(value, dict):
            child = locale.get(key)
            result[key] = merge_tree(
                value, child if isinstance(child, dict) else {}, keep_extra
            )
        elif isinstance(value, str):
            candidate = locale.get(key)
            result[key] = candidate if isinstance(candidate, str) else value
        else:
            result[key] = value
    if keep_extra:
        for key, value in locale.items():
            if key not in base:
                result[key] = value
    return result


def placeholders(text: str) -> list[str]:
    fields: set[str] = set()
    for _, name, _, _ in Formatter().parse(text):
        if name:
            fields.add(name)
    return sorted(fields)


def html_tags(text: str) -> list[tuple[bool, str]]:
    return [
        (bool(close), name.lower())
        for close, name in _TAG_RE.findall(text)
    ]


def load_manifest(i18n_dir: Path = I18N_DIR) -> Manifest:
    path = i18n_dir / MANIFEST_NAME
    data = load_json(path)
    if not isinstance(data, dict):
        raise ValueError(f"{path.name}: root must be an object")
    raw_languages = data.get("languages")
    if not isinstance(raw_languages, list):
        raise ValueError(f"{path.name}: 'languages' must be a list")

    languages: list[ManifestLanguage] = []
    seen: set[str] = set()
    for entry in raw_languages:
        if not isinstance(entry, dict):
            raise ValueError(f"{path.name}: language entries must be objects")
        code = entry.get("code")
        name = entry.get("name")
        native = entry.get("native_name", name)
        if not isinstance(code, str) or not _CODE_RE.fullmatch(code):
            raise ValueError(f"{path.name}: invalid language code {code!r}")
        if code in seen:
            raise ValueError(f"{path.name}: duplicate language code {code!r}")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"{path.name}: missing name for {code!r}")
        if not isinstance(native, str) or not native.strip():
            native = name
        seen.add(code)
        languages.append(ManifestLanguage(
            code=code,
            name=name,
            native_name=native,
            rtl=bool(entry.get("rtl", False)),
        ))

    default = data.get("default", BASE_LANG)
    fallback = data.get("fallback", BASE_LANG)
    if not isinstance(default, str):
        default = BASE_LANG
    if not isinstance(fallback, str):
        fallback = BASE_LANG
    return Manifest(default=default, fallback=fallback, languages=tuple(languages))


def scan_source_keys(src_dir: Path = SRC_DIR) -> tuple[set[str], set[str]]:
    literal: set[str] = set()
    prefixes: set[str] = set()
    for path in src_dir.rglob("*.py"):
        if "tests" in path.parts or "__pycache__" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            func = node.func
            name = (
                func.id if isinstance(func, ast.Name)
                else func.attr if isinstance(func, ast.Attribute)
                else None
            )
            if name != "t":
                continue
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                literal.add(arg.value)
            elif isinstance(arg, ast.JoinedStr) and arg.values:
                first = arg.values[0]
                if (
                    isinstance(first, ast.Constant)
                    and isinstance(first.value, str)
                    and first.value
                ):
                    prefixes.add(first.value)
    return literal, prefixes


def _validate_manifest(
    manifest: Manifest, report: ValidationReport,
) -> None:
    if not manifest.languages:
        report.errors.append("manifest: no languages defined")
        return
    if manifest.default not in manifest.codes:
        report.errors.append(
            f"manifest: default language {manifest.default!r} is not listed"
        )
    if manifest.fallback not in manifest.codes:
        report.errors.append(
            f"manifest: fallback language {manifest.fallback!r} is not listed"
        )
    for language in manifest.languages:
        if not language.name.strip():
            report.errors.append(
                f"manifest: {language.code}: empty English name"
            )
        if not language.native_name.strip():
            report.errors.append(
                f"manifest: {language.code}: empty native name"
            )


def _validate_locale(
    code: str,
    data: dict[str, Any],
    base: dict[str, Any],
    report: ValidationReport,
) -> None:
    locale = flatten(data)
    missing = sorted(set(base) - set(locale))
    extra = sorted(set(locale) - set(base))
    for key in missing[:20]:
        report.errors.append(f"{code}: missing key {key}")
    if len(missing) > 20:
        report.errors.append(
            f"{code}: ... and {len(missing) - 20} more missing keys"
        )
    for key in extra[:20]:
        report.errors.append(f"{code}: extra key {key}")
    if len(extra) > 20:
        report.errors.append(
            f"{code}: ... and {len(extra) - 20} more extra keys"
        )

    for key, value in locale.items():
        if not isinstance(value, str):
            report.errors.append(
                f"{code}: {key} is {type(value).__name__}, expected string"
            )
            continue
        if not value.strip():
            report.errors.append(f"{code}: {key} is empty")

    for key in sorted(set(base) & set(locale)):
        base_value = base[key]
        value = locale[key]
        if not isinstance(base_value, str) or not isinstance(value, str):
            continue
        try:
            base_fields = placeholders(base_value)
            fields = placeholders(value)
        except ValueError as e:
            report.errors.append(f"{code}: {key}: invalid braces: {e}")
            continue
        if fields != base_fields:
            report.errors.append(
                f"{code}: {key}: placeholders {fields} != {base_fields}"
            )
        if html_tags(value) != html_tags(base_value):
            report.errors.append(f"{code}: {key}: HTML tags differ")

    if base:
        translated = sum(
            1 for key, value in base.items() if locale.get(key) != value
        )
        percent = 100.0 * translated / len(base)
        report.coverage[code] = 100.0 if code == BASE_LANG else percent


def validate_catalog(
    i18n_dir: Path = I18N_DIR,
    src_dir: Path = SRC_DIR,
    scan_code: bool = True,
) -> ValidationReport:
    report = ValidationReport()
    try:
        manifest = load_manifest(i18n_dir)
    except (OSError, ValueError, DuplicateKeyError) as e:
        report.errors.append(f"manifest: {e}")
        return report
    _validate_manifest(manifest, report)
    report.languages = list(manifest.codes)

    files = {
        path.stem for path in i18n_dir.glob("*.json")
    } - {MANIFEST_NAME[:-5]}
    for code in manifest.codes:
        if code not in files:
            report.errors.append(f"{code}: missing translation file")
    for code in sorted(files - set(manifest.codes)):
        report.errors.append(f"{code}: file is not registered in the manifest")

    if BASE_LANG not in manifest.codes:
        report.errors.append("manifest: base language 'en' is missing")
        return report

    try:
        base_data = load_json(i18n_dir / f"{BASE_LANG}.json")
    except (OSError, ValueError, DuplicateKeyError) as e:
        report.errors.append(f"{BASE_LANG}: {e}")
        return report
    if not isinstance(base_data, dict):
        report.errors.append(f"{BASE_LANG}: root must be an object")
        return report
    base = flatten(base_data)
    report.key_count = len(base)
    for key, value in base.items():
        if not isinstance(value, str):
            report.errors.append(
                f"{BASE_LANG}: {key} is {type(value).__name__}, "
                "expected string"
            )

    for language in manifest.languages:
        if language.code not in files:
            continue
        try:
            data = load_json(i18n_dir / f"{language.code}.json")
        except (OSError, ValueError, DuplicateKeyError) as e:
            report.errors.append(f"{language.code}: {e}")
            continue
        if not isinstance(data, dict):
            report.errors.append(
                f"{language.code}: root must be an object"
            )
            continue
        _validate_locale(language.code, data, base, report)

    if scan_code:
        literal, prefixes = scan_source_keys(src_dir)
        for key in sorted(literal):
            if key not in base:
                report.errors.append(
                    f"code: t({key!r}) is missing from {BASE_LANG}.json"
                )
        for prefix in sorted(prefixes):
            if not any(key.startswith(prefix) for key in base):
                report.errors.append(
                    f"code: dynamic prefix {prefix!r} has no keys"
                )

    return report


def sync_catalog(
    i18n_dir: Path = I18N_DIR,
    langs: list[str] | None = None,
    keep_extra: bool = False,
    dry_run: bool = False,
) -> list[str]:
    manifest = load_manifest(i18n_dir)
    base_data = load_json(i18n_dir / f"{BASE_LANG}.json")
    if not isinstance(base_data, dict):
        raise ValueError(f"{BASE_LANG}.json: root must be an object")

    targets = [code for code in manifest.codes if code != BASE_LANG]
    if langs is not None:
        unknown = sorted(set(langs) - set(manifest.codes))
        if unknown:
            raise ValueError(f"Unknown language(s): {', '.join(unknown)}")
        targets = [code for code in targets if code in set(langs)]

    changed: list[str] = []
    for code in targets:
        path = i18n_dir / f"{code}.json"
        existing: dict[str, Any] = {}
        if path.exists():
            data = load_json(path)
            if isinstance(data, dict):
                existing = data
        merged = merge_tree(base_data, existing, keep_extra)
        if dry_run:
            changed.append(code)
            continue
        write_json(path, merged)
        changed.append(code)
    return changed


def add_language(
    code: str,
    name: str,
    native_name: str,
    rtl: bool = False,
    i18n_dir: Path = I18N_DIR,
) -> Path:
    if not _CODE_RE.fullmatch(code):
        raise ValueError(f"Invalid language code: {code!r}")
    manifest_path = i18n_dir / MANIFEST_NAME
    manifest_data = load_json(manifest_path)
    if not isinstance(manifest_data, dict):
        raise ValueError(f"{manifest_path.name}: root must be an object")
    languages = manifest_data.get("languages")
    if not isinstance(languages, list):
        raise ValueError(f"{manifest_path.name}: 'languages' must be a list")
    if any(
        isinstance(entry, dict) and entry.get("code") == code
        for entry in languages
    ):
        raise ValueError(f"Language already registered: {code!r}")

    target = i18n_dir / f"{code}.json"
    if target.exists():
        raise ValueError(f"Translation file already exists: {target.name}")

    base_data = load_json(i18n_dir / f"{BASE_LANG}.json")
    if not isinstance(base_data, dict):
        raise ValueError(f"{BASE_LANG}.json: root must be an object")
    write_json(target, base_data)

    languages.append({
        "code": code,
        "name": name,
        "native_name": native_name,
        "rtl": rtl,
    })
    write_json(manifest_path, manifest_data)
    return target
