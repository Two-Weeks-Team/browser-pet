import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from memex_in_browser.rules import Link, evidence_key, normalize_url
from memex_in_browser.store import Store

T0 = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "db")
    yield s
    s.close()


def log(s, **kw):
    base = dict(now=T0, device_id="d", profile_id="p", page_url="https://a.example/", rule="revisit",
                evidence_ids=["e1"], outcome="bubble", reason="ok", text="x", links=[])
    base.update(kw)
    return s.log_decision(**base)


def test_bubble_without_evidence_violates_constraint(store):
    for outcome in ("bubble", "dot"):
        with pytest.raises((sqlite3.IntegrityError, ValueError)):
            log(store, evidence_ids=[], outcome=outcome)
        with pytest.raises(sqlite3.IntegrityError):  # the schema refuses it too, without the store's check
            store._db.execute(
                "INSERT INTO utterance_log (ts, device_id, profile_id, page_key, rule, evidence_ids, evidence_key, "
                "outcome, reason) VALUES ('t','d','p','k','revisit','[]','revisit|',?,'ok')", (outcome,))


def test_drop_without_evidence_is_kept(store):
    log(store, evidence_ids=[], outcome="drop", reason="no_evidence", text=None)
    assert store.recent_log("p", 10)[0].reason == "no_evidence"


def test_unknown_outcome_rejected(store):
    with pytest.raises(sqlite3.IntegrityError):
        log(store, outcome="shout")


def test_spoken_on_page_after_dot_ignores_tracking(store):
    log(store, page_url="https://a.example/x?utm_source=y", outcome="dot", reason="hourly_limit", evidence_ids=["e1"])
    assert store.spoken_on_page("p", normalize_url("https://a.example/x#frag"))
    assert not store.spoken_on_page("other", normalize_url("https://a.example/x"))


def test_drop_does_not_count_as_spoken(store):
    log(store, outcome="drop", reason="duplicate")
    assert not store.spoken_on_page("p", normalize_url("https://a.example/"))


def test_hourly_count_survives_reopen(tmp_path):
    s = Store(tmp_path / "db")
    for i in range(3):
        log(s, outcome="bubble", evidence_ids=[f"e{i}"], page_url=f"https://a.example/{i}")
    log(s, outcome="dot", evidence_ids=["e9"], page_url="https://a.example/9")
    s.close()
    s2 = Store(tmp_path / "db")
    assert s2.bubbles_since("p", T0 - timedelta(hours=1)) == 3
    assert s2.bubbles_since("p", T0 + timedelta(seconds=1)) == 0
    assert s2.bubbles_since("q", T0 - timedelta(hours=1)) == 0
    s2.close()


def test_dots_do_not_count_toward_the_hourly_cap(store):
    """The hourly cap limits bubbles that appear by themselves; a dot waits for a click and is not counted."""
    for i in range(5):
        log(store, outcome="dot", reason="hourly_limit", evidence_ids=[f"d{i}"], page_url=f"https://a.example/d{i}")
    assert store.bubbles_since("p", T0 - timedelta(hours=1)) == 0
    log(store, outcome="bubble", evidence_ids=["b"], page_url="https://a.example/b")
    assert store.bubbles_since("p", T0 - timedelta(hours=1)) == 1


def test_long_text_fields_are_cut_when_stored(store):
    from memex_in_browser.store import MAX_LINK_TITLE_CHARS, MAX_TEXT_CHARS

    uid = log(store, text="가" * 950_000, links=[Link("https://a.example/", "나" * 950_000)])
    row = next(r for r in store.recent_log("p", 10) if r.id == uid)
    assert len(row.text) == MAX_TEXT_CHARS and row.text.endswith("…")
    assert len(row.links[0].title) == MAX_LINK_TITLE_CHARS and row.links[0].title.endswith("…")
    short = log(store, text="짧은 글", links=[Link("https://a.example/s", "짧은 제목")], evidence_ids=["s"],
                page_url="https://a.example/s")
    row = next(r for r in store.recent_log("p", 10) if r.id == short)
    assert (row.text, row.links[0].title) == ("짧은 글", "짧은 제목")


def test_seen_by_evidence_key(store):
    log(store, evidence_ids=["b", "a"], outcome="dot")
    assert store.seen("revisit", evidence_key("revisit", ["a", "b"]), T0 - timedelta(hours=24))
    assert not store.seen("revisit", evidence_key("revisit", ["a"]), T0 - timedelta(hours=24))
    assert not store.seen("revisit", evidence_key("revisit", ["a", "b"]), T0 + timedelta(seconds=1))


def test_rows_carry_device_and_profile(store, tmp_path):
    uid = log(store, links=[Link("https://a.example/", "t")])
    row = store.recent_log("p", 10)[0]
    assert (row.id, row.profile_id, row.page_key, row.rule, row.evidence_ids) == (
        uid, "p", "https://a.example/", "revisit", ("e1",))
    assert row.shown_at is None
    store.mark_shown(uid, T0 + timedelta(seconds=2))
    assert store.recent_log(None, 10)[0].shown_at == (T0 + timedelta(seconds=2)).isoformat()
    db = sqlite3.connect(tmp_path / "db")
    dev, links = db.execute("SELECT device_id, links FROM utterance_log").fetchone()
    assert dev == "d" and json.loads(links) == [{"url": "https://a.example/", "title": "t"}]


def test_recent_log_newest_first_and_limit(store):
    for i in range(5):
        log(store, now=T0 + timedelta(minutes=i), evidence_ids=[f"e{i}"])
    rows = store.recent_log("p", 3)
    assert [r.evidence_ids for r in rows] == [("e4",), ("e3",), ("e2",)]


def test_profiles_upsert(store):
    store.upsert_profile("p1", "업무", "d", T0)
    store.upsert_profile("p1", "개인", "d", T0 + timedelta(hours=1))
    store.upsert_profile("p2", "x", "d", T0)
    rows = {r.profile_id: r for r in store.profiles()}
    assert rows["p1"].name == "개인" and rows["p1"].first_seen == T0.isoformat()
    assert rows["p1"].last_seen == (T0 + timedelta(hours=1)).isoformat() and set(rows) == {"p1", "p2"}


def test_user_version_is_1(tmp_path):
    Store(tmp_path / "db").close()
    assert sqlite3.connect(tmp_path / "db").execute("PRAGMA user_version").fetchone()[0] == 1


def test_wal_mode(tmp_path):
    Store(tmp_path / "db").close()
    assert sqlite3.connect(tmp_path / "db").execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_every_row_needs_a_rule_and_a_reason(store):
    with pytest.raises(sqlite3.IntegrityError):
        log(store, rule="", outcome="drop", reason="unknown_rule", evidence_ids=[])
    with pytest.raises(sqlite3.IntegrityError):
        log(store, outcome="drop", reason="", evidence_ids=[])


def test_spoken_rows_need_string_evidence_ids(store):
    for bad in ([None], [""], [1], ["e1", None]):
        with pytest.raises(ValueError):  # SQLite CHECK cannot look inside the array; the store checks it
            log(store, evidence_ids=bad, outcome="bubble")
