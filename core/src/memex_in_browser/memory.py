"""The SQLCipher store for captured pages and their keyword index."""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import struct
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
from sqlcipher3 import dbapi2

from .capture import CapturedImage, CapturedPage
from .embeddings import DIMENSIONS
from .rules import normalize_url
from .store import SPEECH_SCHEMA, Store

SCHEMA_VERSION = 5
_VECTOR = struct.Struct(f"<{DIMENSIONS}f")
_SEARCH_BATCH = 4096
_MEANING_LIMIT = 5

_V2_SCHEMA = f"""
ALTER TABLE pages ADD COLUMN embedding BLOB CHECK (length(embedding) = {_VECTOR.size});
CREATE INDEX pages_pending_embedding ON pages(id) WHERE embedding IS NULL;
INSERT INTO pages_fts(pages_fts, rank) VALUES ('secure-delete', 1);
DROP TRIGGER pages_update;
CREATE TRIGGER pages_update AFTER UPDATE OF title, body ON pages
WHEN old.title IS NOT new.title OR old.body IS NOT new.body BEGIN
    INSERT INTO pages_fts (pages_fts, rowid, title, body)
    VALUES ('delete', old.id, old.title, old.body);
    INSERT INTO pages_fts (rowid, title, body) VALUES (new.id, new.title, new.body);
END;
"""

_V5_SCHEMA = SPEECH_SCHEMA + """
ALTER TABLE pages ADD COLUMN page_key TEXT NOT NULL DEFAULT '';
CREATE INDEX pages_page_key ON pages(page_key);
CREATE TABLE legacy_import (complete INTEGER PRIMARY KEY CHECK (complete = 1));
CREATE TABLE utterance_memory (
    utterance_id INTEGER NOT NULL REFERENCES utterance_log(id) ON DELETE CASCADE,
    page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
    PRIMARY KEY(utterance_id, page_id)
);
CREATE INDEX utterance_memory_page ON utterance_memory(page_id);
CREATE TRIGGER delete_memory_utterances BEFORE DELETE ON pages BEGIN
    DELETE FROM utterance_log WHERE id IN (SELECT utterance_id FROM utterance_memory WHERE page_id=old.id);
END;
"""

_V4_SCHEMA = f"""
CREATE TABLE page_images (
    id INTEGER PRIMARY KEY,
    page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    alt TEXT NOT NULL,
    thumbnail BLOB NOT NULL,
    embedding BLOB CHECK (length(embedding) = {_VECTOR.size}),
    UNIQUE(page_id, url)
);
CREATE INDEX page_images_pending ON page_images(id) WHERE embedding IS NULL;
"""

_V3_SCHEMA = """
CREATE TABLE page_visits (
    id INTEGER PRIMARY KEY,
    page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
    profile_id TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    reading TEXT NOT NULL
);
CREATE INDEX page_visits_page ON page_visits(page_id);
"""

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


@dataclass(frozen=True)
class PendingEmbedding:
    id: int
    title: str
    body: str


@dataclass(frozen=True)
class PendingImage:
    id: int
    thumbnail: bytes


@dataclass(frozen=True)
class ImageHit(MemoryHit):
    alt: str
    jpeg: str


@dataclass(frozen=True)
class PreviousReading:
    page_id: int
    visit_id: int
    title: str
    profile_name: str
    recorded_at: str
    dwell_ms: int


class MemoryStore:
    def __init__(self, path: Path, key: bytes) -> None:
        if len(key) != 32:
            raise ValueError("the memory key must be 32 bytes")
        new = not path.exists()
        self._db = dbapi2.connect(str(path))
        try:
            self._db.execute(f"""PRAGMA key = "x'{key.hex()}'" """)
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            if not 0 <= version <= SCHEMA_VERSION:
                raise RuntimeError(f"unsupported memory schema version {version}")
            if new:
                os.chmod(path, 0o600)
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA foreign_keys=ON")
            self._db.execute("PRAGMA temp_store=MEMORY")
            self._db.execute("PRAGMA secure_delete=ON")
            if 0 < version < SCHEMA_VERSION:
                self._backup_before_migration(path, version)
            if version < SCHEMA_VERSION:
                changes = "".join(
                    schema for step, schema in enumerate((_SCHEMA, _V2_SCHEMA, _V3_SCHEMA, _V4_SCHEMA, _V5_SCHEMA), 1)
                    if version < step
                )
                self._db.executescript("BEGIN IMMEDIATE;" + changes)
                rows = self._db.execute("SELECT id, url FROM pages WHERE page_key=''").fetchall()
                self._db.executemany(
                    "UPDATE pages SET page_key=? WHERE id=?",
                    [(normalize_url(url), identifier) for identifier, url in rows],
                )
                self._db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                self._db.commit()
        except BaseException:
            self._db.close()
            raise

    def speech_store(self, legacy: Path) -> Store:
        store = Store(connection=self._db)
        store.import_legacy(legacy)
        return store

    def _backup_before_migration(self, path: Path, version: int) -> None:
        # The core owns the data-folder lock. Fold the encrypted WAL into the
        # main file before copying its encrypted bytes.
        busy, _, _ = self._db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if busy:
            raise RuntimeError("could not checkpoint memory before migration")
        backup = path.with_name(f"{path.name}.v{version}.backup")
        if backup.exists():
            return
        with tempfile.NamedTemporaryFile(dir=path.parent) as temporary, path.open("rb") as source:
            shutil.copyfileobj(source, temporary)
            temporary.flush()
            os.fsync(temporary.fileno())
            os.link(temporary.name, backup)

    def close(self) -> None:
        self._db.close()

    def save_page(
        self, url: str, title: str, body: str, profile_id: str, *,
        reading: dict | None = None, recorded_at: datetime | None = None,
        images: list[CapturedImage] | None = None,
    ) -> int:
        with self._db:
            key = normalize_url(url)
            existing = self._find_canonical(key)
            original_url = existing[1] if existing is not None else url
            (page_id,) = self._db.execute(
                "INSERT INTO pages (url, title, body, page_key) VALUES (?, ?, ?, ?) "
                "ON CONFLICT (url) DO UPDATE SET title=excluded.title, body=excluded.body, "
                "embedding=CASE WHEN pages.title=excluded.title AND pages.body=excluded.body "
                "THEN pages.embedding END "
                "RETURNING id",
                (original_url, title, body, key),
            ).fetchone()
            self._record_profile(page_id, profile_id)
            if reading is not None and recorded_at is not None:
                self._db.execute(
                    "INSERT INTO page_visits (page_id, profile_id, recorded_at, reading) VALUES (?, ?, ?, ?)",
                    (page_id, profile_id, recorded_at.isoformat(), json.dumps(reading, ensure_ascii=False)),
                )
            if images:
                self._db.executemany(
                    "INSERT INTO page_images (page_id, url, alt, thumbnail) VALUES (?, ?, ?, ?) "
                    "ON CONFLICT (page_id, url) DO UPDATE SET alt=excluded.alt, thumbnail=excluded.thumbnail, "
                    "embedding=CASE WHEN page_images.thumbnail=excluded.thumbnail THEN page_images.embedding END",
                    [(page_id, image.url, image.alt, image.thumbnail) for image in images],
                )
        return page_id

    def _find_canonical(self, key: str) -> tuple[int, str] | None:
        return self._db.execute("SELECT id, url FROM pages WHERE page_key=? ORDER BY id LIMIT 1", (key,)).fetchone()

    def _record_profile(self, page_id: int, profile_id: str) -> None:
        self._db.execute(
            "INSERT INTO page_profiles (page_id, profile_id) VALUES (?, ?) "
            "ON CONFLICT (page_id, profile_id) DO NOTHING",
            (page_id, profile_id),
        )

    def import_history(self, pages: list[CapturedPage], profile_id: str) -> int:
        added = 0
        with self._db:
            for page in pages:
                key = normalize_url(page.url)
                row = self._find_canonical(key)
                if row is None:
                    row = self._db.execute(
                        "INSERT INTO pages (url, title, body, page_key) VALUES (?, ?, '', ?) RETURNING id, url",
                        (page.url, page.title, key),
                    ).fetchone()
                    added += 1
                self._record_profile(row[0], profile_id)
        return added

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


    def pending_embedding_count(self) -> int:
        return self._db.execute(
            "SELECT (SELECT count(*) FROM pages WHERE embedding IS NULL) "
            "+ (SELECT count(*) FROM page_images WHERE embedding IS NULL)"
        ).fetchone()[0]

    def next_embedding(self) -> PendingEmbedding | None:
        row = self._db.execute(
            "SELECT id, title, body FROM pages WHERE embedding IS NULL ORDER BY id LIMIT 1"
        ).fetchone()
        return None if row is None else PendingEmbedding(*row)

    def write_embedding(self, page: PendingEmbedding, vector: list[float]) -> None:
        with self._db:
            self._db.execute(
                "UPDATE pages SET embedding=? WHERE id=? AND title=? AND body=?",
                (_VECTOR.pack(*vector), page.id, page.title, page.body),
            )

    def next_image(self) -> PendingImage | None:
        row = self._db.execute(
            "SELECT id, thumbnail FROM page_images WHERE embedding IS NULL ORDER BY id LIMIT 1"
        ).fetchone()
        return None if row is None else PendingImage(*row)

    def write_image_embedding(self, image: PendingImage, vector: list[float]) -> None:
        with self._db:
            self._db.execute(
                "UPDATE page_images SET embedding=? WHERE id=? AND thumbnail=?",
                (_VECTOR.pack(*vector), image.id, image.thumbnail),
            )

    def _best_ids(self, cursor, vector: list[float], *, minimum: float = -1.001) -> list[int]:
        # Keep one decrypted batch in memory. Unit-length vectors rank by dot product.
        query = np.asarray(vector, dtype=np.float32)
        best: list[tuple[float, int]] = []
        while rows := cursor.fetchmany(_SEARCH_BATCH):
            identifiers = np.asarray([identifier for identifier, _ in rows], dtype=np.int64)
            batch = np.frombuffer(b"".join(blob for _, blob in rows), dtype="<f4").reshape(-1, DIMENSIONS)
            scores = batch @ query
            order = np.lexsort((identifiers, -scores))[:_MEANING_LIMIT]
            best = sorted(
                best + [(-float(scores[i]), int(identifiers[i])) for i in order if scores[i] >= minimum]
            )[:_MEANING_LIMIT]

        return [identifier for _, identifier in best]

    def search_meaning(self, vector: list[float]) -> list[MemoryHit]:
        rows = self._db.execute("SELECT id, embedding FROM pages WHERE embedding IS NOT NULL")
        return self._page_hits(self._best_ids(rows, vector))

    def _page_hits(self, identifiers: list[int]) -> list[MemoryHit]:
        return [
            MemoryHit(*self._db.execute("SELECT id, url, title FROM pages WHERE id=?", (identifier,)).fetchone())
            for identifier in identifiers
        ]

    def previous_reading(self, key: str) -> PreviousReading | None:
        row = self._db.execute(
            "SELECT pages.id, page_visits.id, pages.title, COALESCE(profiles.name, page_visits.profile_id), "
            "recorded_at, json_extract(reading, '$.dwell_ms') "
            "FROM pages JOIN page_visits ON page_visits.page_id=pages.id "
            "LEFT JOIN profiles ON profiles.profile_id=page_visits.profile_id "
            "WHERE pages.page_key=? AND json_extract(reading, '$.dwell_ms') >= 30000 "
            "ORDER BY recorded_at DESC, page_visits.id DESC LIMIT 1",
            (key,),
        ).fetchone()
        return None if row is None else PreviousReading(*row)

    def related_pages(self, key: str, since: datetime) -> tuple[int, list[MemoryHit]] | None:
        source = self._db.execute(
            "SELECT id, embedding FROM pages WHERE page_key=? AND embedding IS NOT NULL ORDER BY id DESC LIMIT 1",
            (key,),
        ).fetchone()
        if source is None:
            return None
        identifier, encoded = source
        recent = self._db.execute(
            "SELECT id, embedding FROM pages WHERE page_key<>? AND embedding IS NOT NULL "
            "AND EXISTS (SELECT 1 FROM page_visits WHERE page_id=pages.id AND recorded_at>=?)",
            (key, since.isoformat()),
        )
        hits = self._page_hits(self._best_ids(recent, list(_VECTOR.unpack(encoded)), minimum=0.65))
        return (identifier, hits) if hits else None

    def contains_pages(self, identifiers: tuple[int, ...]) -> bool:
        return all(
            self._db.execute("SELECT 1 FROM pages WHERE id=?", (identifier,)).fetchone() is not None
            for identifier in identifiers
        )

    def search_images(self, vector: list[float]) -> list[ImageHit]:
        rows = self._db.execute("SELECT id, embedding FROM page_images WHERE embedding IS NOT NULL")
        results = []
        for identifier in self._best_ids(rows, vector):
            page_id, url, title, alt, thumbnail = self._db.execute(
                "SELECT pages.id, pages.url, pages.title, page_images.alt, page_images.thumbnail "
                "FROM page_images JOIN pages ON page_images.page_id=pages.id WHERE page_images.id=?",
                (identifier,),
            ).fetchone()
            results.append(ImageHit(page_id, url, title, alt, base64.b64encode(thumbnail).decode("ascii")))
        return results

    def delete_page(self, identifier: int, *, url: str) -> bool:
        with self._db:
            cursor = self._db.execute("DELETE FROM pages WHERE id=? AND url=?", (identifier, url))
        return cursor.rowcount == 1
