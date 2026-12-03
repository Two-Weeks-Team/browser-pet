"""Reading and validating soul.md."""

from __future__ import annotations

import hashlib
import os
import string
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from importlib import resources
from pathlib import Path
from types import MappingProxyType
from typing import Any

import yaml

from .paths import soul_path
from .rules import RULES

SOUL_FORMAT = 1


@dataclass(frozen=True)
class RuleConfig:
    enabled: bool
    template: str


@dataclass(frozen=True)
class Soul:
    name: str
    speech: str
    max_per_page: int
    max_per_hour: int
    quiet_sites: tuple[str, ...]
    rules: Mapping[str, RuleConfig]
    persona: str
    version: str
    source: str = field(default="", repr=False, compare=False)  # the exact text that parsed


class SoulError(ValueError):
    """soul.md is unreadable or invalid. The message names the place and the key."""


class _DuplicateKey(Exception):
    def __init__(self, key: object, line: int) -> None:
        super().__init__(key, line)
        self.key, self.line = key, line


class _StrictLoader(yaml.SafeLoader):
    """SafeLoader that refuses a key repeated in one mapping (YAML would keep only the last value)."""

    def construct_mapping(self, node, deep=False):  # type: ignore[override]
        if isinstance(node, yaml.MappingNode):
            seen = set()
            for key_node, _ in node.value:
                key = self.construct_object(key_node, deep=True)
                try:
                    hashable = key in seen
                except TypeError:
                    continue  # unhashable keys fail in the base class with its own error
                if hashable:
                    raise _DuplicateKey(key, key_node.start_mark.line)
                seen.add(key)
        return super().construct_mapping(node, deep=deep)


def _split_front_matter(text: str) -> tuple[str, str]:
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != "---":
        raise SoulError("soul.md line 1: front matter must start with '---'")
    for i in range(1, len(lines)):
        if lines[i].rstrip("\r\n") == "---":
            return "".join(lines[1:i]), "".join(lines[i + 1 :])
    raise SoulError("soul.md: front matter is not closed with '---'")


def _check_template(rule: str, template: Any) -> str:
    if not isinstance(template, str) or not template.strip():
        raise SoulError(f"rules.{rule}.template: must be non-empty text")
    allowed = RULES[rule].vars
    try:
        parsed = list(string.Formatter().parse(template))
    except ValueError as e:
        raise SoulError(f"rules.{rule}.template: {e}") from e
    for _literal, field, spec, conversion in parsed:
        if field is None:
            continue
        if not field.isidentifier():
            raise SoulError(f"rules.{rule}.template: placeholder {{{field}}} must be a plain name")
        if conversion is not None or spec:
            raise SoulError(f"rules.{rule}.template: placeholder {{{field}}} must not have a conversion or format")
        if field not in allowed:
            raise SoulError(
                f"rules.{rule}.template: unknown placeholder {{{field}}}; allowed: {', '.join(sorted(allowed))}"
            )
    return template


# soul.md may lower the speech caps, never raise them above the product's limits.
MAX_PER_PAGE_RANGE = (1, 1)
MAX_PER_HOUR_RANGE = (0, 3)


def _int(data: Mapping[str, Any], key: str, allowed: tuple[int, int]) -> int:
    value = data.get(key)
    low, high = allowed
    shown = str(low) if low == high else f"{low}-{high}"
    if type(value) is not int or not low <= value <= high:
        raise SoulError(f"{key}: must be a whole number in {shown}, got {value!r}")
    return value


def parse_soul(text: str) -> Soul:
    """Parse soul.md. Every failure is a SoulError, whatever raised it underneath."""
    try:
        return _parse(text)
    except SoulError:
        raise
    except Exception as e:  # noqa: BLE001 - a bad file must never escape as anything else
        raise SoulError(f"soul.md: cannot be read ({type(e).__name__}: {e})") from e


def _parse(text: str) -> Soul:
    front, body = _split_front_matter(text)
    try:
        data = yaml.load(front, Loader=_StrictLoader)  # noqa: S506 - SafeLoader subclass
    except _DuplicateKey as e:
        raise SoulError(f"soul.md line {e.line + 2}: duplicate key {e.key!r}; keep one") from e
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        where = f" line {mark.line + 2}" if mark is not None else ""
        raise SoulError(f"soul.md{where}: front matter is not valid YAML") from e
    except ValueError as e:  # e.g. "name: 2026-13-01" is read as a date and fails
        raise SoulError(f"soul.md: front matter has a value YAML cannot read ({e}); quote text values") from e
    if not isinstance(data, dict):
        raise SoulError("soul.md: front matter must be a mapping of keys")
    if type(data.get("format")) is not int or data.get("format") != SOUL_FORMAT:  # true == 1 in Python
        raise SoulError(f"format: unsupported value {data.get('format')!r}; this core reads format {SOUL_FORMAT}")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        raise SoulError("name: must be non-empty text (quote it if YAML reads it as a date or number)")
    speech = data.get("speech", "")
    if not isinstance(speech, str):
        raise SoulError("speech: must be text")
    max_per_page = _int(data, "max_per_page", MAX_PER_PAGE_RANGE)
    max_per_hour = _int(data, "max_per_hour", MAX_PER_HOUR_RANGE)
    quiet = data.get("quiet_sites")
    if quiet is None:  # missing or null; false, 0 and "" are mistakes, not "no sites"
        quiet = []
    if not isinstance(quiet, list) or not all(isinstance(q, str) and q.strip() for q in quiet):
        raise SoulError("quiet_sites: must be a list of host names")
    raw_rules = data.get("rules")
    if raw_rules is None:
        raw_rules = {}
    if not isinstance(raw_rules, dict):
        raise SoulError("rules: must be a mapping of rule names")
    rules: dict[str, RuleConfig] = {}
    for rule_name, cfg in raw_rules.items():
        if rule_name not in RULES:
            raise SoulError(f"rules.{rule_name}: unknown rule; known: {', '.join(RULES)}")
        if not isinstance(cfg, dict):
            raise SoulError(f"rules.{rule_name}: must be a mapping with enabled and template")
        enabled = cfg.get("enabled", True)
        if not isinstance(enabled, bool):
            raise SoulError(f"rules.{rule_name}.enabled: must be true or false")
        rules[rule_name] = RuleConfig(enabled, _check_template(rule_name, cfg.get("template")))
    for rule_name in RULES:
        rules.setdefault(rule_name, RuleConfig(False, ""))
    return Soul(
        name=name.strip(),
        speech=speech,
        max_per_page=max_per_page,
        max_per_hour=max_per_hour,
        quiet_sites=tuple(q.strip().lower().strip(".") for q in quiet),
        rules=MappingProxyType(rules),
        persona=body.strip(),
        version=hashlib.sha256(text.encode("utf-8")).hexdigest()[:12],
        source=text,
    )


def load_soul(path: Path) -> Soul:
    try:
        text = Path(path).read_bytes().decode("utf-8")
    except UnicodeDecodeError as e:
        raise SoulError(f"{Path(path).name}: not UTF-8 text") from e
    except OSError as e:
        raise SoulError(f"{Path(path).name}: cannot read ({e.strerror})") from e
    return parse_soul(text)


def silent_soul(soul: Soul) -> Soul:
    """The same soul with every rule turned off, used when no soul.md has ever parsed."""
    rules = {k: replace(v, enabled=False) for k, v in soul.rules.items()}
    return replace(soul, rules=rules, version="silent:" + soul.version, source="")


def default_soul_text() -> str:
    return resources.files("memex_in_browser").joinpath("default_soul.md").read_text(encoding="utf-8")


def ensure_soul(h: Path) -> Path:
    p = soul_path(h)
    if not p.exists():
        tmp = p.with_suffix(".md.tmp")
        tmp.write_text(default_soul_text(), encoding="utf-8")
        os.replace(tmp, p)
    return p
