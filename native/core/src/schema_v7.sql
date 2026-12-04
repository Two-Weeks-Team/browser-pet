CREATE TABLE feed_events (
    id TEXT PRIMARY KEY,
    profile_id TEXT NOT NULL,
    video_id TEXT NOT NULL,
    topic TEXT NOT NULL,
    source TEXT NOT NULL CHECK(source IN ('impression','recommendation','search')),
    impression_id TEXT REFERENCES feed_events(id) ON DELETE CASCADE,
    seen_at INTEGER NOT NULL,
    CHECK((source='recommendation') = (impression_id IS NOT NULL))
);
CREATE INDEX feed_events_time ON feed_events(seen_at);
CREATE INDEX feed_events_parent ON feed_events(impression_id);
CREATE TABLE feed_health (
    profile_id TEXT PRIMARY KEY,
    broken INTEGER NOT NULL CHECK(broken IN (0, 1)),
    checked_at INTEGER NOT NULL
);
CREATE TABLE wiki_sentences (
    id INTEGER PRIMARY KEY,
    topic_key TEXT NOT NULL,
    page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
    sentence TEXT NOT NULL,
    source_excerpt TEXT NOT NULL,
    recorded_at INTEGER NOT NULL,
    UNIQUE (topic_key, page_id, sentence)
);
CREATE INDEX wiki_sentences_source ON wiki_sentences(page_id);

CREATE TRIGGER invalidate_wiki_source AFTER UPDATE OF title, body ON pages
WHEN old.title IS NOT new.title OR old.body IS NOT new.body
BEGIN
    DELETE FROM wiki_sentences WHERE page_id=old.id;
END;
