from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import MappingProxyType

import pytest

from memex_in_browser.arbiter import Candidate, Outcome, decide
from memex_in_browser.soul import RuleConfig, parse_soul, default_soul_text
from memex_in_browser.store import Store

T0 = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)


class FakeHistory:
    def __init__(self, spoken=False, bubbles=0, seen=False):
        self._spoken, self._bubbles, self._seen = spoken, bubbles, seen
        self.calls = []

    def spoken_on_page(self, profile_id, page_key):
        self.calls.append(("spoken_on_page", profile_id, page_key))
        return self._spoken

    def bubbles_since(self, profile_id, since):
        self.calls.append(("bubbles_since", profile_id, since))
        return self._bubbles

    def seen(self, rule, evidence_key, since):
        self.calls.append(("seen", rule, evidence_key, since))
        return self._seen


@pytest.fixture
def soul():
    return parse_soul(default_soul_text())


@pytest.fixture
def history():
    return FakeHistory()


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "db")
    yield s
    s.close()


def valid_revisit(page="https://a.example/x", ev="e1", title="제목", profile="p"):
    return Candidate(
        rule="revisit", profile_id=profile, page_url=page, evidence_ids=(ev,),
        facts={"last_visit_at": "2026-11-28T10:00:00+00:00", "profile_name": "업무", "dwell_seconds": 720, "title": title},
    )


def run(c, soul, history, typing=False, now=T0):
    return decide(c, now=now, typing=typing, soul=soul, history=history)


# one test per row of the decision table
def test_1_unknown_rule(soul, history):
    d = run(replace(valid_revisit(), rule="weather"), soul, history)
    assert (d.outcome, d.reason, d.text, d.links) == (Outcome.DROP, "unknown_rule", None, ())


def test_2_rule_disabled(soul, history):
    rules = dict(soul.rules, revisit=RuleConfig(False, soul.rules["revisit"].template))
    d = run(valid_revisit(), replace(soul, rules=MappingProxyType(rules)), history)
    assert (d.outcome, d.reason) == (Outcome.DROP, "rule_disabled")


def test_3_no_evidence_ids(soul, history):
    d = run(replace(valid_revisit(), evidence_ids=()), soul, history)
    assert (d.outcome, d.reason) == (Outcome.DROP, "no_evidence")


def test_3_missing_facts(soul, history):
    d = run(replace(valid_revisit(), facts={"profile_name": "a"}), soul, history)
    assert (d.outcome, d.reason) == (Outcome.DROP, "no_evidence")


def test_3_blank_evidence_id_is_no_evidence(soul, history):
    d = run(replace(valid_revisit(), evidence_ids=("",)), soul, history)
    assert (d.outcome, d.reason) == (Outcome.DROP, "no_evidence")


def test_4_quiet_site_and_subdomain(soul, history):
    quiet = replace(soul, quiet_sites=("a.example",))
    assert run(valid_revisit(page="https://a.example/x"), quiet, history).reason == "quiet_site"
    assert run(valid_revisit(page="https://news.A.example/x"), quiet, history).reason == "quiet_site"
    assert run(valid_revisit(page="https://ba.example/x"), quiet, history).outcome == Outcome.BUBBLE


def test_5_already_on_page(soul):
    h = FakeHistory(spoken=True)
    d = run(valid_revisit(page="https://a.example/x?utm_source=1#f"), soul, h)
    assert (d.outcome, d.reason) == (Outcome.DROP, "already_on_page")
    assert ("spoken_on_page", "p", "https://a.example/x") in h.calls


def test_6_duplicate(soul):
    h = FakeHistory(seen=True)
    d = run(valid_revisit(), soul, h)
    assert (d.outcome, d.reason) == (Outcome.DROP, "duplicate")
    assert ("seen", "revisit", 'revisit|["e1"]', T0 - timedelta(hours=24)) in h.calls


def test_7_typing_defers(soul, history):
    d = run(valid_revisit(), soul, history, typing=True)
    assert (d.outcome, d.reason, d.text) == (Outcome.DEFER, "typing", None)


def test_8_hourly_limit_is_dot_with_text(soul):
    h = FakeHistory(bubbles=3)
    d = run(valid_revisit(), soul, h)
    assert (d.outcome, d.reason) == (Outcome.DOT, "hourly_limit")
    assert d.text and d.links
    assert ("bubbles_since", "p", T0 - timedelta(hours=1)) in h.calls


def test_8_zero_hourly_cap_always_dot(soul, history):
    d = run(valid_revisit(), replace(soul, max_per_hour=0), history)
    assert d.outcome == Outcome.DOT


def test_9_ok(soul, history):
    d = run(valid_revisit(), soul, history)
    assert (d.outcome, d.reason) == (Outcome.BUBBLE, "ok")


def test_order_disabled_before_no_evidence(soul, history):
    rules = dict(soul.rules, revisit=RuleConfig(False, ""))
    d = run(replace(valid_revisit(), evidence_ids=()), replace(soul, rules=MappingProxyType(rules)), history)
    assert d.reason == "rule_disabled"


def test_twenty_candidates_without_evidence_all_drop(soul, history):
    ds = [decide(Candidate("revisit", "p", f"https://a.example/{i}", (), {}), now=T0, typing=False, soul=soul,
                 history=history) for i in range(20)]
    assert {d.outcome for d in ds} == {Outcome.DROP} and {d.reason for d in ds} == {"no_evidence"}


def test_fourth_valid_candidate_in_hour_becomes_dot(soul, store):
    outs = []
    for i in range(5):
        c = valid_revisit(page=f"https://a.example/{i}", ev=f"e{i}")
        d = decide(c, now=T0, typing=False, soul=soul, history=store)
        store.log_decision(now=T0, device_id="d", profile_id=c.profile_id, page_url=c.page_url, rule=c.rule,
                           evidence_ids=c.evidence_ids, outcome=d.outcome, reason=d.reason, text=d.text, links=d.links)
        outs.append(d.outcome)
    assert outs == ["bubble"] * 3 + ["dot"] * 2


def test_hourly_cap_is_per_profile(soul, store):
    for i in range(3):
        c = valid_revisit(page=f"https://a.example/{i}", ev=f"e{i}")
        d = decide(c, now=T0, typing=False, soul=soul, history=store)
        store.log_decision(now=T0, device_id="d", profile_id="p", page_url=c.page_url, rule=c.rule,
                           evidence_ids=c.evidence_ids, outcome=d.outcome, reason=d.reason, text=d.text, links=d.links)
    other = decide(valid_revisit(page="https://a.example/9", ev="e9", profile="q"), now=T0, typing=False, soul=soul,
                   history=store)
    assert other.outcome == Outcome.BUBBLE


def test_same_page_with_tracking_only_once(soul, store):
    outs = []
    for i, url in enumerate(["https://a.example/x?utm_source=a", "https://A.example/x#top", "https://a.example/x/"]):
        c = valid_revisit(page=url, ev=f"e{i}")
        d = decide(c, now=T0, typing=False, soul=soul, history=store)
        store.log_decision(now=T0, device_id="d", profile_id="p", page_url=c.page_url, rule=c.rule,
                           evidence_ids=c.evidence_ids, outcome=d.outcome, reason=d.reason, text=d.text, links=d.links)
        outs.append((d.outcome, d.reason))
    assert outs == [("bubble", "ok"), ("drop", "already_on_page"), ("drop", "already_on_page")]


def test_bubble_text_from_template_only(soul, history):
    d = decide(valid_revisit(title='<img src=x onerror=alert(1)>'), now=T0, typing=False, soul=soul, history=history)
    assert d.text == "이 페이지는 5일 전 '업무' 프로필에서 12분 읽었어요." and d.links[0].title == '<img src=x onerror=alert(1)>'


def test_template_value_with_braces_is_literal(soul, history):
    c = replace(valid_revisit(), facts=dict(valid_revisit().facts, profile_name="{when}{0}"))
    d = run(c, soul, history)
    assert d.text == "이 페이지는 5일 전 '{when}{0}' 프로필에서 12분 읽었어요."


def test_javascript_page_url_gets_no_link(soul, history):
    d = run(valid_revisit(page="javascript:alert(1)"), soul, history)
    assert d.links == ()


@pytest.mark.parametrize("ids", [(None,), (1,), ("",), ("  ",), ("e1", None), ("e1", 2), ({"id": "e1"},), (["e1"],)])
def test_3_evidence_ids_must_be_non_empty_strings(soul, history, ids):
    d = run(replace(valid_revisit(), evidence_ids=ids), soul, history)
    assert (d.outcome, d.reason) == (Outcome.DROP, "no_evidence")


@pytest.mark.parametrize("dwell", ["NaN", "nan", "inf", "-Infinity", float("nan"), float("inf")])
def test_3_non_finite_dwell_is_no_evidence(soul, history, dwell):
    c = valid_revisit()
    d = run(replace(c, facts=dict(c.facts, dwell_seconds=dwell)), soul, history)
    assert (d.outcome, d.reason) == (Outcome.DROP, "no_evidence")
