from datetime import datetime, timezone

import pytest

from memex_in_browser.rules import (
    RULES,
    Link,
    MissingFacts,
    evidence_key,
    links_for,
    normalize_url,
    render,
    template_vars,
)


def test_normalize_drops_tracking_and_fragment():
    assert normalize_url("HTTPS://Example.com:443/a/?utm_source=x&b=2&a=1#top") == "https://example.com/a?a=1&b=2"


def test_normalize_keeps_root_slash():
    assert normalize_url("https://example.com") == "https://example.com/"


def test_normalize_drops_click_ids_and_keeps_non_default_port():
    assert (
        normalize_url("http://a.example:8123/x?fbclid=1&gclid=2&mc_eid=3&utm_campaign=z")
        == "http://a.example:8123/x"
    )
    assert normalize_url("http://a.example:80/") == "http://a.example/"


def test_revisit_vars_today_and_days():
    now = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)
    f = {"last_visit_at": "2026-11-28T10:00:00+00:00", "profile_name": "업무", "dwell_seconds": 720, "title": "t"}
    assert template_vars("revisit", f, now) == {"when": "5일 전", "profile_name": "업무", "minutes": "12"}
    f2 = dict(f, last_visit_at=now.isoformat(), dwell_seconds=10)
    assert template_vars("revisit", f2, now)["when"] == "오늘" and template_vars("revisit", f2, now)["minutes"] == "1"


def test_revisit_yesterday():
    now = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)
    f = {"last_visit_at": "2026-12-02T15:00:00+00:00", "profile_name": "a", "dwell_seconds": 60, "title": "t"}
    assert template_vars("revisit", f, now)["when"] == "어제"


def test_missing_fact_raises():
    with pytest.raises(MissingFacts):
        template_vars("revisit", {"profile_name": "a"}, datetime.now(timezone.utc))
    with pytest.raises(MissingFacts):
        template_vars("related_pages", {"pages": []}, datetime.now(timezone.utc))


def test_bad_fact_values_raise_missing_facts():
    now = datetime.now(timezone.utc)
    base = {"last_visit_at": "2026-11-28T10:00:00+00:00", "profile_name": "a", "dwell_seconds": 60, "title": "t"}
    with pytest.raises(MissingFacts):
        template_vars("revisit", dict(base, last_visit_at="not a date"), now)
    with pytest.raises(MissingFacts):
        template_vars("revisit", dict(base, last_visit_at="2026-11-28T10:00:00"), now)  # no time zone
    with pytest.raises(MissingFacts):
        template_vars("revisit", dict(base, dwell_seconds="x"), now)


def test_other_rule_vars():
    now = datetime.now(timezone.utc)
    pages = [{"url": "https://a.example/", "title": "a"}] * 3
    assert template_vars("related_pages", {"pages": pages}, now) == {"count": "3"}
    assert template_vars("wiki_updated", {"topic": "전세", "topic_id": "t1"}, now) == {"topic": "전세"}
    assert template_vars("feed_ready", {"period": "이번 주"}, now) == {"period": "이번 주"}


def test_links_drop_non_http():
    pages = [{"url": "javascript:alert(1)", "title": "x"}, {"url": "https://a.example/", "title": "<b>a</b>"}]
    assert links_for("related_pages", "https://p.example/", {"pages": pages}) == (Link("https://a.example/", "<b>a</b>"),)


def test_links_revisit_and_limits():
    assert links_for("revisit", "https://p.example/x", {"title": "T"}) == (Link("https://p.example/x", "T"),)
    assert links_for("revisit", "javascript:alert(1)", {"title": "T"}) == ()
    pages = [{"url": f"https://a.example/{i}", "title": str(i)} for i in range(8)]
    assert len(links_for("related_pages", "https://p.example/", {"pages": pages})) == 5
    assert links_for("wiki_updated", "https://p.example/", {"topic": "a", "topic_id": "b"}) == ()


def test_render_and_registry():
    assert set(RULES) == {"revisit", "related_pages", "wiki_updated", "feed_ready"}
    assert render("{a}-{b}", {"a": "1", "b": "<x>"}) == "1-<x>"


def test_evidence_key_sorted():
    assert evidence_key("revisit", ["b", "a"]) == 'revisit|["a","b"]'


def test_day_difference_uses_local_calendar(monkeypatch):
    from conftest import set_local_tz

    set_local_tz(monkeypatch, "Asia/Seoul")
    # 2026-12-04 00:00 in Seoul vs 2026-11-28 19:00 in Seoul: six calendar days.
    now = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)
    f = {"last_visit_at": "2026-11-28T10:00:00+00:00", "profile_name": "a", "dwell_seconds": 60, "title": "t"}
    assert template_vars("revisit", f, now)["when"] == "6일 전"


@pytest.mark.parametrize("url,key", [
    ("http://[::1]:9876/a?utm_source=test#x", "http://[::1]:9876/a"),
    ("http://[2001:DB8::1]/", "http://[2001:db8::1]/"),
    ("https://[2001:db8::1]:443/p/", "https://[2001:db8::1]/p"),
])
def test_normalize_keeps_ipv6_brackets(url, key):
    assert normalize_url(url) == key
    assert normalize_url(key) == key


def test_evidence_key_does_not_merge_ids_that_contain_commas():
    from memex_in_browser.rules import evidence_key

    assert evidence_key("revisit", ["a,b", "c"]) != evidence_key("revisit", ["a", "b,c"])
    assert evidence_key("revisit", ["b", "a"]) == evidence_key("revisit", ["a", "b"])
