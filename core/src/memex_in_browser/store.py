"""SQLite store for profiles and the speech log. Only the core process opens it."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlcipher3 import dbapi2

from .rules import Link, evidence_key, normalize_url

SCHEMA_VERSION = 1

SPEECH_SCHEMA = """
CREATE TABLE profiles (
    profile_id TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    device_id  TEXT NOT NULL,
    first_seen TEXT NOT NULL,
    last_seen  TEXT NOT NULL
);
CREATE TABLE utterance_log (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           TEXT NOT NULL,
    device_id    TEXT NOT NULL,
    profile_id   TEXT NOT NULL,
    page_key     TEXT NOT NULL,
    rule         TEXT NOT NULL CHECK (length(rule) > 0),
    evidence_ids TEXT NOT NULL CHECK (json_valid(evidence_ids) AND json_type(evidence_ids) = 'array'),
    evidence_key TEXT NOT NULL,
    outcome      TEXT NOT NULL CHECK (outcome IN ('bubble','dot','drop','defer')),
    reason       TEXT NOT NULL CHECK (length(reason) > 0),
    text         TEXT,
    links        TEXT NOT NULL DEFAULT '[]',
    shown_at     TEXT,
    CHECK (outcome NOT IN ('bubble','dot') OR json_array_length(evidence_ids) > 0)
);
CREATE INDEX utterance_profile_ts ON utterance_log (profile_id, ts);
CREATE INDEX utterance_page ON utterance_log (profile_id, page_key);
CREATE INDEX utterance_evidence ON utterance_log (evidence_key, ts);
"""


@dataclass(frozen=True)
class ProfileRow:
    profile_id: str
    name: str
    device_id: str
    first_seen: str
    last_seen: str


@dataclass(frozen=True)
class LogRow:
    id: int
    ts: str
    profile_id: str
    page_key: str
    rule: str
    evidence_ids: tuple[str, ...]
    outcome: str
    reason: str
    text: str | None
    shown_at: str | None
    links: tuple[Link, ...] = ()


# Long text is cut when it is stored, so one row cannot fill the side panel's reply (1 MB per message).
MAX_TEXT_CHARS = 2000
MAX_LINK_TITLE_CHARS = 300


def _cut(value: str | None, limit: int) -> str | None:
    if value is None or len(value) <= limit:
        return value
    return value[: limit - 1] + "…"


def _ts(t: datetime) -> str:
    if t.tzinfo is None:
        raise ValueError("timestamps must be time-zone aware")
    return t.astimezone(timezone.utc).isoformat()


class Store:
    def __init__(self, path: Path | None = None, *, connection: dbapi2.Connection | None = None) -> None:
        if connection is not None:
            self._db = connection
            return
        new = path is not None and not path.exists()
        self._db = sqlite3.connect(":memory:" if path is None else path, isolation_level=None)
        if new:
            os.chmod(path, 0o600)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            self._db.executescript("BEGIN;" + SPEECH_SCHEMA + f"PRAGMA user_version = {SCHEMA_VERSION};COMMIT;")
        elif version != SCHEMA_VERSION:
            self._db.close()
            raise RuntimeError(f"database user_version {version} is newer than this core ({SCHEMA_VERSION})")

    def import_legacy(self, path: Path) -> None:
        if self._db.execute("SELECT 1 FROM legacy_import").fetchone():
            return
        with self._db:
            if path.exists():
                old = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
                try:
                    version = old.execute("PRAGMA user_version").fetchone()[0]
                    if version != SCHEMA_VERSION:
                        raise RuntimeError("unsupported legacy speech database")
                    profiles = old.execute("SELECT profile_id, name, device_id, first_seen, last_seen FROM profiles")
                    log = old.execute(
                        "SELECT id, ts, device_id, profile_id, page_key, rule, evidence_ids, evidence_key, "
                        "outcome, reason, text, links, shown_at FROM utterance_log"
                    )
                    self._db.executemany(
                        "INSERT INTO profiles (profile_id, name, device_id, first_seen, last_seen) VALUES (?,?,?,?,?)",
                        profiles,
                    )
                    self._db.executemany(
                        "INSERT INTO utterance_log (id, ts, device_id, profile_id, page_key, rule, evidence_ids, evidence_key, "
                        "outcome, reason, text, links, shown_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        log,
                    )
                finally:
                    old.close()
            self._db.execute("INSERT INTO legacy_import VALUES (1)")

    def close(self) -> None:
        self._db.close()

    # profiles
    def upsert_profile(self, profile_id: str, name: str, device_id: str, now: datetime) -> None:
        t = _ts(now)
        with self._db:
            self._db.execute(
                "INSERT INTO profiles (profile_id, name, device_id, first_seen, last_seen) VALUES (?,?,?,?,?) "
                "ON CONFLICT(profile_id) DO UPDATE SET name=excluded.name, device_id=excluded.device_id, "
                "last_seen=excluded.last_seen",
                (profile_id, name, device_id, t, t),
            )

    def profiles(self) -> list[ProfileRow]:
        rows = self._db.execute(
            "SELECT profile_id, name, device_id, first_seen, last_seen FROM profiles ORDER BY first_seen, profile_id"
        ).fetchall()
        return [ProfileRow(*r) for r in rows]

    # speech log
    def log_decision(
        self,
        *,
        now: datetime,
        device_id: str,
        profile_id: str,
        page_url: str,
        rule: str,
        evidence_ids: Sequence[object],
        outcome: str,
        reason: str,
        text: str | None,
        links: Sequence[Link],
        memory_page_ids: Sequence[int] = (),
    ) -> int:
        ids = list(evidence_ids)  # logged exactly as received, even when they are not valid ids
        if str(outcome) in ("bubble", "dot") and not (ids and all(isinstance(e, str) and e.strip() for e in ids)):
            raise ValueError("a bubble or dot needs at least one evidence id, all non-empty strings")
        key_parts = [e if isinstance(e, str) else json.dumps(e, sort_keys=True) for e in ids]
        with self._db:
            cur = self._db.execute(
                "INSERT INTO utterance_log (ts, device_id, profile_id, page_key, rule, evidence_ids, evidence_key, "
                "outcome, reason, text, links) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    _ts(now),
                    device_id,
                    profile_id,
                    normalize_url(page_url),
                    rule,
                    json.dumps(ids, ensure_ascii=False),
                    evidence_key(rule, key_parts),
                    str(outcome),
                    reason,
                    _cut(text, MAX_TEXT_CHARS),
                    json.dumps([{"url": l.url, "title": _cut(l.title, MAX_LINK_TITLE_CHARS)} for l in links],
                               ensure_ascii=False),
                ),
            )
            if memory_page_ids:
                self._db.executemany(
                    "INSERT INTO utterance_memory (utterance_id, page_id) VALUES (?, ?)",
                    [(int(cur.lastrowid), page_id) for page_id in memory_page_ids],
                )
        return int(cur.lastrowid)

    def mark_shown(self, utterance_id: int, now: datetime) -> None:
        with self._db:
            self._db.execute(
                "UPDATE utterance_log SET shown_at = ? WHERE id = ? AND shown_at IS NULL", (_ts(now), int(utterance_id))
            )

    def recent_log(self, profile_id: str | None, limit: int) -> list[LogRow]:
        sql = (
            "SELECT id, ts, profile_id, page_key, rule, evidence_ids, outcome, reason, text, shown_at, links "
            "FROM utterance_log"
        )
        args: tuple = ()
        if profile_id is not None:
            sql += " WHERE profile_id = ?"
            args = (profile_id,)
        sql += " ORDER BY id DESC LIMIT ?"
        return self._log_rows(sql, (*args, max(0, int(limit))))

    def log_by_ids(self, profile_id: str, ids: Sequence[int]) -> list[LogRow]:
        """This profile's rows with these ids, newest first."""
        if not ids:
            return []
        marks = ",".join("?" * len(ids))
        return self._log_rows(
            "SELECT id, ts, profile_id, page_key, rule, evidence_ids, outcome, reason, text, shown_at, links "
            f"FROM utterance_log WHERE profile_id = ? AND id IN ({marks}) ORDER BY id DESC",
            (profile_id, *(int(i) for i in ids)),
        )

    def _log_rows(self, sql: str, args: tuple) -> list[LogRow]:
        rows = self._db.execute(sql, args).fetchall()
        return [
            LogRow(
                r[0], r[1], r[2], r[3], r[4], tuple(json.loads(r[5])), r[6], r[7], r[8], r[9],
                tuple(Link(x["url"], x["title"]) for x in json.loads(r[10])),
            )
            for r in rows
        ]

    # HistoryView
    def spoken_on_page(self, profile_id: str, page_key: str) -> bool:
        row = self._db.execute(
            "SELECT 1 FROM utterance_log WHERE profile_id = ? AND page_key = ? AND outcome IN ('bubble','dot') LIMIT 1",
            (profile_id, page_key),
        ).fetchone()
        return row is not None

    def bubbles_since(self, profile_id: str, since: datetime) -> int:
        return self._db.execute(
            "SELECT count(*) FROM utterance_log WHERE profile_id = ? AND outcome = 'bubble' AND ts >= ?",
            (profile_id, _ts(since)),
        ).fetchone()[0]

    def seen(self, rule: str, evidence_key: str, since: datetime) -> bool:
        row = self._db.execute(
            "SELECT 1 FROM utterance_log WHERE rule = ? AND evidence_key = ? AND outcome IN ('bubble','dot') "
            "AND ts >= ? LIMIT 1",
            (rule, evidence_key, _ts(since)),
        ).fetchone()
        return row is not None
