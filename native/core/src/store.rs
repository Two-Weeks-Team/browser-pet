use crate::{StoreResult, open_memory};
use hmac::{Hmac, Mac};
use mib_reading_rules::{capture_allowed, normalize_url};
use regex::Regex;
use rusqlite::{Connection, OptionalExtension};
use serde::Serialize;
use sha2::Sha256;
use std::path::Path;
use std::sync::LazyLock;

pub const DIMENSIONS: usize = 256;
const SEARCH_LIMIT: usize = 5;
static TERMS: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"[^\W_]+").expect("the static expression is valid"));

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct SearchHit {
    pub id: i64,
    pub url: String,
    pub title: String,
}

pub struct MemoryStore {
    db: Connection,
    key: [u8; 32],
}

fn digest(key: &[u8; 32], canonical: &str) -> [u8; 32] {
    let mut tag = Hmac::<Sha256>::new_from_slice(key).expect("SHA-256 HMAC accepts a 32-byte key");
    tag.update(b"memex-deleted-page:");
    tag.update(canonical.as_bytes());
    tag.finalize().into_bytes().into()
}

fn find_canonical(db: &Connection, key: &str) -> rusqlite::Result<Option<(i64, String)>> {
    db.query_row(
        "SELECT id, url FROM pages WHERE page_key=?1 ORDER BY id LIMIT 1",
        [key],
        |row| Ok((row.get(0)?, row.get(1)?)),
    )
    .optional()
}

fn record_profile(db: &Connection, identifier: i64, profile: &str) -> rusqlite::Result<()> {
    db.execute(
        "INSERT INTO page_profiles(page_id, profile_id) VALUES (?1, ?2) ON CONFLICT DO NOTHING",
        (identifier, profile),
    )?;
    Ok(())
}

fn hit(row: &rusqlite::Row<'_>) -> rusqlite::Result<SearchHit> {
    Ok(SearchHit {
        id: row.get(0)?,
        url: row.get(1)?,
        title: row.get(2)?,
    })
}

impl MemoryStore {
    pub fn open(path: &Path, key: [u8; 32]) -> StoreResult<Self> {
        Ok(Self {
            db: open_memory(path, &key)?,
            key,
        })
    }

    pub fn connection(&self) -> &Connection {
        &self.db
    }

    pub fn save(
        &mut self,
        url: &str,
        title: &str,
        body: &str,
        profile: &str,
    ) -> rusqlite::Result<Option<i64>> {
        let (url, title, body) = (url.trim(), title.trim(), body.trim());
        let Some(canonical) =
            normalize_url(url).filter(|_| !body.is_empty() && capture_allowed(url, title, body))
        else {
            return Ok(None);
        };
        let title = if title.is_empty() { url } else { title };
        let transaction = self.db.transaction()?;
        let stored = find_canonical(&transaction, &canonical)?;
        let original = stored
            .as_ref()
            .map(|(_, address)| address.as_str())
            .unwrap_or(url);
        transaction.execute(
            "DELETE FROM deleted_pages WHERE url_digest=?1",
            [digest(&self.key, &canonical)],
        )?;
        let identifier = transaction.query_row(
            "INSERT INTO pages(url, title, body, page_key) VALUES (?1, ?2, ?3, ?4)
             ON CONFLICT (url) DO UPDATE SET title=excluded.title, body=excluded.body, embedding_failed=0,
             embedding=CASE WHEN pages.title=excluded.title AND pages.body=excluded.body THEN pages.embedding END
             RETURNING id",
            (original, title, body, canonical),
            |row| row.get(0),
        )?;
        record_profile(&transaction, identifier, profile)?;
        transaction.commit()?;
        Ok(Some(identifier))
    }

    pub fn keywords(&self, query: &str) -> rusqlite::Result<Vec<SearchHit>> {
        let expression = TERMS
            .find_iter(query)
            .take(16)
            .map(|term| format!("\"{}\"*", term.as_str()))
            .collect::<Vec<_>>()
            .join(" AND ");
        if expression.is_empty() {
            return Ok(Vec::new());
        }
        let mut statement = self.db.prepare(
            "SELECT p.id, p.url, p.title FROM pages_fts JOIN pages p ON p.id=pages_fts.rowid
             WHERE pages_fts MATCH ?1 ORDER BY bm25(pages_fts), p.id LIMIT 20",
        )?;
        statement.query_map([expression], hit)?.collect()
    }

    pub fn meaning(&self, query: &[f32; DIMENSIONS]) -> rusqlite::Result<Vec<SearchHit>> {
        let mut statement = self
            .db
            .prepare("SELECT id, embedding FROM pages WHERE embedding IS NOT NULL")?;
        let mut rows = statement.query([])?;
        let mut best = Vec::with_capacity(SEARCH_LIMIT + 1);
        while let Some(row) = rows.next()? {
            let identifier = row.get::<_, i64>(0)?;
            let blob = row.get_ref(1)?.as_blob()?;
            let score = blob
                .chunks_exact(4)
                .zip(query)
                .map(|(bytes, query)| {
                    let value = f32::from_le_bytes(
                        bytes.try_into().expect("stored floats occupy four bytes"),
                    );
                    value * query
                })
                .sum::<f32>();
            if !score.is_finite() {
                continue;
            }
            best.push((identifier, score));
            best.sort_by(|(left_id, left_score), (right_id, right_score)| {
                right_score
                    .total_cmp(left_score)
                    .then(left_id.cmp(right_id))
            });
            best.truncate(SEARCH_LIMIT);
        }
        let mut fetch = self
            .db
            .prepare("SELECT id, url, title FROM pages WHERE id=?1")?;
        best.into_iter()
            .map(|(identifier, _)| fetch.query_row([identifier], hit))
            .collect()
    }

    pub fn delete(&mut self, identifier: i64, url: &str) -> rusqlite::Result<bool> {
        let transaction = self.db.transaction()?;
        let key: Option<String> = transaction
            .query_row(
                "SELECT page_key FROM pages WHERE id=?1 AND url=?2",
                (identifier, url),
                |row| row.get(0),
            )
            .optional()?;
        let Some(key) = key else { return Ok(false) };
        transaction.execute(
            "INSERT OR IGNORE INTO deleted_pages VALUES (?1)",
            [digest(&self.key, &key)],
        )?;
        transaction.execute("DELETE FROM pages WHERE page_key=?1", [key])?;
        transaction.commit()?;
        Ok(true)
    }
}
