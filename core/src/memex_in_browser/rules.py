"""The speech rules: what facts each rule needs, template variables, links and rendering."""

from __future__ import annotations

import json

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


@dataclass(frozen=True)
class Link:
    url: str
    title: str


@dataclass(frozen=True)
class RuleSpec:
    name: str
    required_facts: frozenset[str]
    vars: frozenset[str]


RULES: Mapping[str, RuleSpec] = {
    "revisit": RuleSpec(
        "revisit",
        frozenset({"last_visit_at", "profile_name", "dwell_seconds", "title"}),
        frozenset({"when", "profile_name", "minutes"}),
    ),
    "related_pages": RuleSpec("related_pages", frozenset({"pages"}), frozenset({"count"})),
    "wiki_updated": RuleSpec("wiki_updated", frozenset({"topic", "topic_id"}), frozenset({"topic"})),
    "feed_ready": RuleSpec("feed_ready", frozenset({"period"}), frozenset({"period"})),
}

MAX_LINKS = 5
_TRACKING_KEYS = frozenset({"fbclid", "gclid", "mc_eid"})
_DEFAULT_PORTS = {"http": 80, "https": 443}


class MissingFacts(ValueError):
    """A candidate lacks a fact its rule needs, or a fact has an unusable value."""


def normalize_url(url: str) -> str:
    """Canonical page key: lower-case scheme/host, no default port, fragment or tracking query."""
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    try:
        port = parts.port
    except ValueError:
        port = None
    if ":" in host:
        host = f"[{host}]"  # IPv6 literal: hostname drops the brackets, a netloc needs them
    netloc = host  # user:password@ is dropped; it is not part of a page's identity
    if port is not None and port != _DEFAULT_PORTS.get(scheme):
        netloc = f"{host}:{port}"
    path = parts.path
    if path.endswith("/"):
        path = path.rstrip("/")
    if not path:
        path = "/"
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_KEYS
    ]
    query.sort(key=lambda kv: kv[0])
    return urlunsplit((scheme, netloc, path, urlencode(query), ""))


def is_http_url(url: Any) -> bool:
    if not isinstance(url, str):
        return False
    try:
        scheme = urlsplit(url.strip()).scheme.lower()
    except ValueError:
        return False
    return scheme in ("http", "https")


def evidence_key(rule: str, evidence_ids: Sequence[str]) -> str:
    """Order-free key for duplicate checks. JSON keeps ["a,b", "c"] and ["a", "b,c"] apart."""
    return rule + "|" + json.dumps(sorted(evidence_ids), ensure_ascii=False, separators=(",", ":"))


def _require(rule: str, facts: Mapping[str, Any]) -> RuleSpec:
    spec = RULES[rule]
    missing = sorted(k for k in spec.required_facts if facts.get(k) in (None, ""))
    if missing:
        raise MissingFacts(f"{rule}: missing {', '.join(missing)}")
    return spec


def _when(last_visit_at: Any, now: datetime) -> str:
    try:
        last = datetime.fromisoformat(str(last_visit_at))
    except ValueError as e:
        raise MissingFacts(f"revisit: last_visit_at is not ISO 8601: {last_visit_at!r}") from e
    if last.tzinfo is None:
        raise MissingFacts("revisit: last_visit_at has no time zone")
    days = (now.astimezone().date() - last.astimezone().date()).days
    if days <= 0:
        return "오늘"
    if days == 1:
        return "어제"
    return f"{days}일 전"


def template_vars(rule: str, facts: Mapping[str, Any], now: datetime) -> dict[str, str]:
    _require(rule, facts)
    if rule == "revisit":
        try:
            dwell = float(facts["dwell_seconds"])
        except (TypeError, ValueError) as e:
            raise MissingFacts("revisit: dwell_seconds is not a number") from e
        if not math.isfinite(dwell):
            raise MissingFacts("revisit: dwell_seconds is not a finite number")
        return {
            "when": _when(facts["last_visit_at"], now),
            "profile_name": str(facts["profile_name"]),
            "minutes": str(max(1, round(dwell / 60))),
        }
    if rule == "related_pages":
        pages = facts["pages"]
        if not isinstance(pages, list) or not pages:
            raise MissingFacts("related_pages: pages must be a non-empty list")
        return {"count": str(len(pages))}
    if rule == "wiki_updated":
        return {"topic": str(facts["topic"])}
    if rule == "feed_ready":
        return {"period": str(facts["period"])}
    raise KeyError(rule)


def links_for(rule: str, page_url: str, facts: Mapping[str, Any]) -> tuple[Link, ...]:
    if rule == "revisit":
        candidates = [(page_url, facts.get("title", ""))]
    elif rule == "related_pages":
        pages = facts.get("pages") or []
        candidates = [(p.get("url"), p.get("title", "")) for p in pages if isinstance(p, Mapping)]
    else:
        return ()
    out = [Link(str(u).strip(), str(t)) for u, t in candidates if is_http_url(u)]
    return tuple(out[:MAX_LINKS])


def render(template: str, values: Mapping[str, str]) -> str:
    return template.format_map(values)
