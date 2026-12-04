"""Encrypted memory storage with the app stopped and restarted between reads."""

import json
import sqlite3

import pytest
from sqlcipher3 import dbapi2

from memex_in_browser.capture import CapturedPage
from memex_in_browser.memory import MemoryStore, _SCHEMA


KEY = bytes(range(32))
URL = "https://fixture.test/reading/lease"
TOKEN = "재검색용임대차합성본문"


def test_page_is_searchable_after_reopening_and_plain_sqlite_cannot_read_it(tmp_path):
    path = tmp_path / "memory.sqlite3"
    store = MemoryStore(path, KEY)
    identifier = store.save_page(URL, "합성 임대차 문서", TOKEN, "profile-a")
    assert TOKEN.encode() not in path.read_bytes()
    assert TOKEN.encode() not in path.with_name("memory.sqlite3-wal").read_bytes()
    store.close()

    with sqlite3.connect(path) as plaintext:
        with pytest.raises(sqlite3.DatabaseError):
            plaintext.execute("SELECT body FROM pages").fetchall()
    with pytest.raises(dbapi2.DatabaseError):
        MemoryStore(path, b"w" * 32)

    reopened = MemoryStore(path, KEY)
    try:
        [result] = reopened.search_keywords("임대차")
        assert (result.id, result.url, result.title) == (identifier, URL, "합성 임대차 문서")
    finally:
        reopened.close()


def test_resaving_a_page_replaces_its_searchable_content(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3", KEY)
    try:
        old = store.save_page(URL, "이전계약", "기존 문구", "profile-a")
        new = store.save_page(URL, "갱신계약", "새로운 내용", "profile-b")
        assert old == new
        assert store.search_keywords("이전계약") == []
        assert [result.url for result in store.search_keywords("갱신계약")] == [URL]
        assert store.search_keywords('"') == []
    finally:
        store.close()


def test_embedding_ranking_and_deletion_survive_restarts(tmp_path):
    path = tmp_path / "memory.sqlite3"
    left = [1.0] + [0.0] * 255
    right = [0.0, 1.0] + [0.0] * 254
    store = MemoryStore(path, KEY)
    first = store.save_page(URL, "임대차", TOKEN, "profile-a")
    second = store.save_page(URL + "-other", "계약갱신", "추가 안내", "profile-b")
    third = store.save_page(URL + "-third", "커피", "드립 커피", "profile-b")
    for vector in (left, left, right):
        pending = store.next_embedding()
        assert pending is not None
        store.write_embedding(pending, vector)
    assert store.next_embedding() is None
    assert [hit.id for hit in store.search_meaning(left)] == [first, second, third]
    store.close()

    reopened = MemoryStore(path, KEY)
    assert [hit.id for hit in reopened.search_meaning(left)] == [first, second, third]
    assert reopened.delete_page(first, url=URL)
    assert not reopened.delete_page(first, url=URL)
    assert [hit.id for hit in reopened.search_meaning(left)] == [second, third]
    assert not reopened.search_keywords(TOKEN)
    reopened.close()

    restarted = MemoryStore(path, KEY)
    assert [hit.id for hit in restarted.search_meaning(left)] == [second, third]
    assert not restarted.search_keywords(TOKEN)
    restarted.close()


def test_stale_embedding_cannot_replace_edited_content(tmp_path):
    store = MemoryStore(tmp_path / "memory.sqlite3", KEY)
    identifier = store.save_page(URL, "임대차", TOKEN, "profile-a")
    stale = store.next_embedding()
    assert stale is not None
    store.save_page(URL, "계약갱신", "신규 내용", "profile-b")
    store.write_embedding(stale, [1.0] + [0.0] * 255)
    assert store.search_meaning([1.0] + [0.0] * 255) == []
    pending = store.next_embedding()
    assert pending is not None
    assert pending.id == identifier
    assert pending.body == "신규 내용"
    store.close()


def test_encrypted_v1_migration_uses_only_a_temporary_encrypted_backup(tmp_path, monkeypatch):
    path = tmp_path / "memory.sqlite3"
    with dbapi2.connect(str(path)) as old:
        old.execute(f"""PRAGMA key = "x'{KEY.hex()}'" """)
        old.executescript(_SCHEMA + "PRAGMA user_version = 1;")
        old.execute("INSERT INTO pages (url, title, body) VALUES (?, ?, ?)", (URL, "임대차", TOKEN))
    old.close()

    original = MemoryStore._backup_before_migration

    def inspect_backup(self, source, backup, staging):
        original(self, source, backup, staging)
        assert backup.stat().st_mode & 0o777 == 0o600
        assert TOKEN.encode() not in backup.read_bytes()
        with dbapi2.connect(str(backup)) as old:
            old.execute(f"""PRAGMA key = "x'{KEY.hex()}'" """)
            assert old.execute("PRAGMA user_version").fetchone() == (1,)
            assert old.execute("SELECT body FROM pages").fetchone() == (TOKEN,)
        old.close()

    monkeypatch.setattr(MemoryStore, "_backup_before_migration", inspect_backup)
    migrated = MemoryStore(path, KEY)
    assert [row.url for row in migrated.search_keywords(TOKEN)] == [URL]
    assert migrated.pending_embedding_count() == 1
    migrated.close()
    assert list(tmp_path.glob("*.migration*")) == []


def test_related_pages_use_only_other_recent_saved_readings(tmp_path):
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    store = MemoryStore(tmp_path / "memory.sqlite3", KEY)
    vector = [1.0] + [0.0] * 255
    current = store.save_page(URL, "기준", TOKEN, "fixture")
    recent_url = URL + "-recent"
    recent = store.save_page(recent_url, "관련", TOKEN, "fixture", reading={"dwell_ms": 20_000}, recorded_at=now)
    store.save_page(URL + "-old", "오래된 기록", TOKEN, "fixture",
                    reading={"dwell_ms": 20_000}, recorded_at=now - timedelta(days=31))
    for _ in range(3):
        pending = store.next_embedding()
        assert pending is not None
        store.write_embedding(pending, vector)

    identifier, hits = store.related_pages(URL, now - timedelta(days=30))
    assert identifier == current
    assert [hit.id for hit in hits] == [recent]
    store.delete_page(recent, url=recent_url)
    assert store.related_pages(URL, now - timedelta(days=30)) is None
    store.close()


def test_two_readings_of_one_page_accumulate_and_delete_together(tmp_path):
    from datetime import datetime, timedelta, timezone

    path = tmp_path / "memory.sqlite3"
    t0 = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    t1 = t0 + timedelta(days=2)
    first = {"dwell_ms": 31_000, "clicks": [{"type": "a", "region": 2}]}
    second = {"dwell_ms": 75_000, "clicks": [{"type": "button", "region": 1}]}
    store = MemoryStore(path, KEY)
    identifier = store.save_page(URL, "임대차", TOKEN, "a", reading=first, recorded_at=t0)
    assert store.save_page(URL + "?utm_source=fixture", "임대차", TOKEN, "b", reading=second, recorded_at=t1) == identifier
    store.close()

    reopened = MemoryStore(path, KEY)
    rows = reopened._db.execute(
        "SELECT recorded_at, profile_id, reading FROM page_visits WHERE page_id=? ORDER BY recorded_at",
        (identifier,),
    ).fetchall()
    assert [(date, profile, json.loads(reading)) for date, profile, reading in rows] == [
        (t0.isoformat(), "a", first), (t1.isoformat(), "b", second),
    ]
    assert [hit.id for hit in reopened.search_keywords(TOKEN)] == [identifier]
    assert reopened.delete_page(identifier, url=URL)
    assert reopened._db.execute("SELECT count(*) FROM page_visits").fetchone() == (0,)
    reopened.close()


def test_history_import_cannot_restore_deleted_canonical_page(tmp_path):
    path = tmp_path / "memory.sqlite3"
    original = MemoryStore(path, KEY)
    identifier = original.save_page(URL, "임대차", TOKEN, "a")
    assert original.delete_page(identifier, url=URL)
    original.close()

    reopened = MemoryStore(path, KEY)
    variant = CapturedPage(URL + "?utm_source=fixture", "임대차", "")
    assert reopened.import_history([variant], "b") == 0
    assert reopened.search_keywords("임대차") == []
    reopened.save_page(URL, "임대차", "다시 저장함", "b")
    assert len(reopened.search_keywords("임대차")) == 1
    reopened.close()
