"""The SQLCipher store for captured pages and their keyword index."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from sqlcipher3 import dbapi2

SCHEMA_VERSION = 1

_SCHEMA = """
CREATE TABLE pages (
    id INTEGER PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    body TEXT NOT NULL
);
CREATE TABLE page_profiles (
    page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
    profile_id TEXT NOT NULL,
    PRIMARY KEY (page_id, profile_id)
);
CREATE VIRTUAL TABLE pages_fts USING fts5(
    title, body, content='pages', content_rowid='id',
    tokenize='unicode61 remove_diacritics 2', prefix='2 3'
);
CREATE TRIGGER pages_insert AFTER INSERT ON pages BEGIN
    INSERT INTO pages_fts (rowid, title, body) VALUES (new.id, new.title, new.body);
END;
CREATE TRIGGER pages_delete AFTER DELETE ON pages BEGIN
    INSERT INTO pages_fts (pages_fts, rowid, title, body)
    VALUES ('delete', old.id, old.title, old.body);
END;
CREATE TRIGGER pages_update AFTER UPDATE ON pages BEGIN
    INSERT INTO pages_fts (pages_fts, rowid, title, body)
    VALUES ('delete', old.id, old.title, old.body);
    INSERT INTO pages_fts (rowid, title, body) VALUES (new.id, new.title, new.body);
END;
"""


@dataclass(frozen=True)
class MemoryHit:
    id: int
    url: str
    title: str


class MemoryStore:
    def __init__(self, path: Path, key: bytes) -> None:
        if len(key) != 32:
            raise ValueError("the memory key must be 32 bytes")
        new = not path.exists()
        self._db = dbapi2.connect(str(path))
        try:
            self._db.execute(f"""PRAGMA key = "x'{key.hex()}'" """)
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, SCHEMA_VERSION):
                raise RuntimeError(f"unsupported memory schema version {version}")
            if new:
                os.chmod(path, 0o600)
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA foreign_keys=ON")
            self._db.execute("PRAGMA temp_store=MEMORY")
            if version == 0:
                self._db.executescript(
                    "BEGIN;" + _SCHEMA + f"PRAGMA user_version = {SCHEMA_VERSION};COMMIT;"
                )
        except BaseException:
            self._db.close()
            raise

    def close(self) -> None:
        self._db.close()

    def save_page(self, url: str, title: str, body: str, profile_id: str) -> int:
        with self._db:
            (page_id,) = self._db.execute(
                "INSERT INTO pages (url, title, body) VALUES (?, ?, ?) "
                "ON CONFLICT (url) DO UPDATE SET title=excluded.title, body=excluded.body "
                "RETURNING id",
                (url, title, body),
            ).fetchone()
            self._db.execute(
                "INSERT INTO page_profiles (page_id, profile_id) VALUES (?, ?) "
                "ON CONFLICT (page_id, profile_id) DO NOTHING",
                (page_id, profile_id),
            )
        return page_id

    def search_keywords(self, query: str) -> list[MemoryHit]:
        terms = re.findall(r"[^\W_]+", query)[:16]
        if not terms:
            return []
        expression = " AND ".join(f'"{term}"*' for term in terms)
        rows = self._db.execute(
            "SELECT p.id, p.url, p.title FROM pages_fts "
            "JOIN pages p ON p.id=pages_fts.rowid "
            "WHERE pages_fts MATCH ? ORDER BY bm25(pages_fts), p.id LIMIT 20",
            (expression,),
        )
        return [MemoryHit(*row) for row in rows]
