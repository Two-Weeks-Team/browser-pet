"""Encrypted memory storage with the app stopped and restarted between reads."""

import sqlite3

import pytest
from sqlcipher3 import dbapi2

from memex_in_browser.memory import MemoryStore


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
