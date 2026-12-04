CREATE TABLE pages (
    id INTEGER PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    body TEXT NOT NULL
, embedding BLOB CHECK (length(embedding) = 1024), page_key TEXT NOT NULL DEFAULT '', embedding_failed INTEGER NOT NULL DEFAULT 0);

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

CREATE TRIGGER pages_update AFTER UPDATE OF title, body ON pages
WHEN old.title IS NOT new.title OR old.body IS NOT new.body BEGIN
    INSERT INTO pages_fts (pages_fts, rowid, title, body)
    VALUES ('delete', old.id, old.title, old.body);
    INSERT INTO pages_fts (rowid, title, body) VALUES (new.id, new.title, new.body);
END;

CREATE TABLE page_visits (
    id INTEGER PRIMARY KEY,
    page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
    profile_id TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    reading TEXT NOT NULL
);

CREATE INDEX page_visits_page ON page_visits(page_id);

CREATE TABLE page_images (
    id INTEGER PRIMARY KEY,
    page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    alt TEXT NOT NULL,
    thumbnail BLOB NOT NULL,
    embedding BLOB CHECK (length(embedding) = 1024), embedding_failed INTEGER NOT NULL DEFAULT 0,
    UNIQUE(page_id, url)
);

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

CREATE TABLE deleted_pages (url_digest BLOB PRIMARY KEY NOT NULL);

CREATE TABLE embedding_model (revision TEXT NOT NULL, dimensions INTEGER NOT NULL);

CREATE INDEX pages_pending_embedding ON pages(id) WHERE embedding IS NULL AND embedding_failed=0;

CREATE INDEX page_images_pending ON page_images(id) WHERE embedding IS NULL AND embedding_failed=0;

INSERT INTO pages_fts(pages_fts, rank) VALUES ('secure-delete', 1);

INSERT INTO embedding_model (revision, dimensions) VALUES ('7505ef2f8ddef45efef6d060865f27989b3c9cec', 256);
