"""The speech arbiter: the only place that decides whether the cat speaks.

`decide` is a pure function. It reads the clock only through `now` and history only
through `HistoryView`; the caller writes the decision to the speech log.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Protocol
from urllib.parse import urlsplit

from .rules import RULES, Link, MissingFacts, evidence_key, links_for, normalize_url, render, template_vars
from .soul import Soul

HOUR = timedelta(hours=1)
DUPLICATE_WINDOW = timedelta(hours=24)


@dataclass(frozen=True)
class Candidate:
    rule: str
    profile_id: str
    page_url: str
    evidence_ids: tuple[Any, ...]  # as received; only non-empty strings count as evidence
    facts: Mapping[str, Any]
    memory_page_ids: tuple[int, ...] = ()


class Outcome(StrEnum):
    BUBBLE = "bubble"
    DOT = "dot"
    DROP = "drop"
    DEFER = "defer"


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    reason: str
    text: str | None = None
    links: tuple[Link, ...] = ()


class HistoryView(Protocol):
    def spoken_on_page(self, profile_id: str, page_key: str) -> bool: ...
    def bubbles_since(self, profile_id: str, since: datetime) -> int: ...
    def seen(self, rule: str, evidence_key: str, since: datetime) -> bool: ...


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def _is_quiet(url: str, quiet_sites: tuple[str, ...]) -> bool:
    host = _host(url)
    return bool(host) and any(host == q or host.endswith("." + q) for q in quiet_sites)


def decide(c: Candidate, *, now: datetime, typing: bool, soul: Soul, history: HistoryView) -> Decision:
    if c.rule not in RULES:
        return Decision(Outcome.DROP, "unknown_rule")
    cfg = soul.rules.get(c.rule)
    if cfg is None or not cfg.enabled:
        return Decision(Outcome.DROP, "rule_disabled")
    ids = tuple(c.evidence_ids)
    if not ids or not all(isinstance(e, str) and e.strip() for e in ids):
        return Decision(Outcome.DROP, "no_evidence")
    try:
        values = template_vars(c.rule, c.facts, now)
    except MissingFacts:
        return Decision(Outcome.DROP, "no_evidence")
    if _is_quiet(c.page_url, soul.quiet_sites):
        return Decision(Outcome.DROP, "quiet_site")
    if history.spoken_on_page(c.profile_id, normalize_url(c.page_url)):
        return Decision(Outcome.DROP, "already_on_page")
    if history.seen(c.rule, evidence_key(c.rule, ids), now - DUPLICATE_WINDOW):
        return Decision(Outcome.DROP, "duplicate")
    if typing:
        return Decision(Outcome.DEFER, "typing")
    text = render(cfg.template, values)
    links = links_for(c.rule, c.page_url, c.facts)
    if history.bubbles_since(c.profile_id, now - HOUR) >= soul.max_per_hour:
        return Decision(Outcome.DOT, "hourly_limit", text, links)
    return Decision(Outcome.BUBBLE, "ok", text, links)
