use mib_reading_rules::contains_secret;
use rusqlite::{Connection, OptionalExtension};
use serde::Serialize;
use serde_json::Value;
use std::collections::BTreeMap;

const WEEK_SECONDS: i64 = 7 * 24 * 60 * 60;

fn id(value: &Value, expected: usize) -> Option<&str> {
    value.as_str().filter(|value| {
        value.len() == expected
            && value
                .bytes()
                .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'-' | b'_'))
    })
}

fn topic(title: &str) -> &'static str {
    let title = title.to_lowercase();
    let topics = [
        (
            "technology",
            [
                "software",
                "programming",
                "developer",
                "코딩",
                "개발자",
                "인공지능",
            ],
        ),
        (
            "music",
            ["album", "concert", "song", "playlist", "뮤직", "노래"],
        ),
        (
            "food",
            ["cooking", "recipe", "pasta", "레시피", "요리", "음식"],
        ),
        (
            "sports",
            ["football", "basketball", "baseball", "축구", "야구", "농구"],
        ),
        (
            "travel",
            ["travel", "airport", "walking tour", "여행", "공항", "산책"],
        ),
        (
            "news",
            ["news", "breaking", "interview", "뉴스", "속보", "인터뷰"],
        ),
    ];
    topics
        .into_iter()
        .find(|(_, words)| words.iter().any(|word| title.contains(word)))
        .map(|(name, _)| name)
        .unwrap_or("other")
}

pub fn receive(db: &Connection, profile: &str, event: &Value, now: i64) -> rusqlite::Result<bool> {
    if event["kind"] == "health" {
        let Some(broken) = event["broken"].as_bool() else {
            return Ok(false);
        };
        db.execute(
            "INSERT INTO feed_health(profile_id,broken,checked_at) VALUES(?1,?2,?3)
             ON CONFLICT(profile_id) DO UPDATE SET broken=excluded.broken, checked_at=excluded.checked_at",
            (profile, broken, now),
        )?;
        return Ok(true);
    }
    let Some(event_id) = id(&event["event_id"], 36) else {
        return Ok(false);
    };
    match event["kind"].as_str() {
        Some("impression" | "search") => {
            let Some(video) = id(&event["video_id"], 11) else {
                return Ok(false);
            };
            let Some(title) = event["title"]
                .as_str()
                .filter(|title| title.chars().count() <= 300 && !contains_secret(title))
            else {
                return Ok(false);
            };
            let source = event["kind"].as_str().expect("matched a source kind");
            Ok(db.execute(
                "INSERT OR IGNORE INTO feed_events(id,profile_id,video_id,topic,source,seen_at)
                 VALUES(?1,?2,?3,?4,?5,?6)",
                (event_id, profile, video, topic(title), source, now),
            )? == 1)
        }
        Some("recommendation") => {
            let Some(parent) = id(&event["impression_id"], 36) else {
                return Ok(false);
            };
            Ok(db.execute(
                "INSERT OR IGNORE INTO feed_events(id,profile_id,video_id,topic,source,impression_id,seen_at)
                 SELECT ?1, profile_id, video_id, topic, 'recommendation', id, ?4 FROM feed_events
                 WHERE id=?2 AND profile_id=?3 AND source='impression'",
                (event_id, parent, profile, now),
            )? == 1)
        }
        _ => Ok(false),
    }
}

pub fn clear_profile(db: &mut Connection, profile: &str) -> rusqlite::Result<usize> {
    let transaction = db.transaction()?;
    let removed = transaction.execute("DELETE FROM feed_events WHERE profile_id=?1", [profile])?;
    transaction.execute("DELETE FROM feed_health WHERE profile_id=?1", [profile])?;
    if removed > 0 {
        transaction.execute("DELETE FROM utterance_log WHERE rule='feed_ready'", [])?;
    }
    transaction.commit()?;
    Ok(removed)
}

#[derive(Default, Serialize)]
pub struct Counts {
    pub impression: u32,
    pub recommendation: u32,
    pub search: u32,
}

#[derive(Serialize)]
pub struct Report {
    pub collecting: bool,
    pub broken: bool,
    pub topics: BTreeMap<String, Counts>,
}

pub fn report(db: &Connection, now: i64) -> rusqlite::Result<Report> {
    let start: Option<i64> =
        db.query_row("SELECT min(seen_at) FROM feed_events", [], |row| row.get(0))?;
    let collecting = start.is_none_or(|start| now.saturating_sub(start) < WEEK_SECONDS);
    let broken = db
        .query_row(
            "SELECT 1 FROM feed_health WHERE broken=1 LIMIT 1",
            [],
            |_| Ok(()),
        )
        .optional()?
        .is_some();
    let mut report = Report {
        collecting,
        broken,
        topics: BTreeMap::new(),
    };
    if !collecting {
        let mut rows = db.prepare(
            "SELECT topic, source, count(*) FROM feed_events WHERE seen_at>=?1 GROUP BY topic, source",
        )?;
        let rows = rows.query_map([now - WEEK_SECONDS], |row| {
            Ok((
                row.get::<_, String>(0)?,
                row.get::<_, String>(1)?,
                row.get(2)?,
            ))
        })?;
        for row in rows {
            let (topic, source, count) = row?;
            let counts = report.topics.entry(topic).or_default();
            match source.as_str() {
                "impression" => counts.impression = count,
                "recommendation" => counts.recommendation = count,
                "search" => counts.search = count,
                _ => {}
            }
        }
    }
    Ok(report)
}
