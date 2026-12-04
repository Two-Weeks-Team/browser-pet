use crate::soul::{RULES, Soul, render};
use crate::store::MemoryStore;
use chrono::{DateTime, Duration, Local, SecondsFormat, Utc};
use mib_reading_rules::{capture_allowed, normalize_url};
use rusqlite::{Connection, OptionalExtension};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, HashMap, HashSet};
use std::path::Path;
use std::sync::mpsc::SyncSender;
use url::Url;

#[derive(Clone, Debug, Deserialize, Serialize)]
pub struct Link {
    pub url: String,
    pub title: String,
}

#[derive(Default)]
struct Tab {
    page: String,
    visible: bool,
    input: Option<DateTime<Utc>>,
}

struct Peer {
    profile: String,
    outgoing: SyncSender<Value>,
    tabs: HashMap<i64, Tab>,
}

pub struct Candidate {
    pub rule: String,
    pub profile: String,
    pub page: String,
    pub evidence: Vec<String>,
    pub values: BTreeMap<&'static str, String>,
    pub links: Vec<Link>,
    pub pages: Vec<i64>,
}

pub struct Speech {
    pub soul: Soul,
    peers: HashMap<u64, Peer>,
    deferred: Vec<(DateTime<Utc>, Candidate)>,
}

fn timestamp(time: DateTime<Utc>) -> String {
    time.to_rfc3339_opts(SecondsFormat::Micros, false)
}

impl Speech {
    pub fn new(home: &Path) -> Self {
        Self {
            soul: Soul::load(home),
            peers: HashMap::new(),
            deferred: Vec::new(),
        }
    }

    pub fn connect(&mut self, id: u64, profile: &str, outgoing: SyncSender<Value>) {
        self.peers.insert(
            id,
            Peer {
                profile: profile.into(),
                outgoing,
                tabs: HashMap::new(),
            },
        );
    }

    pub fn disconnect(&mut self, id: u64) {
        self.peers.remove(&id);
    }

    pub fn refresh_soul(&mut self) {
        if self.soul.refresh() {
            let message = json!({"type":"soul", "soul_name":self.soul.name, "soul_version":self.soul.version});
            for peer in self.peers.values() {
                let _ = peer.outgoing.try_send(message.clone());
            }
        }
    }

    pub fn tab(&mut self, peer: u64, message: &Value) -> Option<String> {
        let peer = self.peers.get_mut(&peer)?;
        let tab = peer.tabs.entry(message["tab_id"].as_i64()?).or_default();
        let url = message["url"].as_str().unwrap_or_default();
        let canonical = normalize_url(url).unwrap_or_default();
        let visible = message["visible"].as_bool().unwrap_or(true);
        let changed = visible && (!tab.visible || tab.page != canonical);
        if !tab.page.is_empty() && tab.page != canonical {
            tab.input = None;
        }
        tab.page = canonical;
        tab.visible = visible;
        (changed && capture_allowed(url, "", "")).then(|| url.to_owned())
    }

    pub fn forget_tab(&mut self, peer: u64, message: &Value) {
        if let Some(peer) = self.peers.get_mut(&peer)
            && let Some(tab) = message["tab_id"].as_i64()
        {
            peer.tabs.remove(&tab);
        }
    }

    pub fn is_open(&self, profile: &str, page: &str) -> bool {
        normalize_url(page).is_some_and(|key| {
            self.peers.values().any(|peer| {
                peer.profile == profile
                    && peer.tabs.values().any(|tab| tab.visible && tab.page == key)
            })
        })
    }

    pub fn clear_feed_candidates(&mut self) {
        self.deferred
            .retain(|(_, candidate)| candidate.rule != "feed_ready");
    }

    pub fn input(&mut self, peer: u64, message: &Value, now: DateTime<Utc>) {
        let age = message["age_ms"].as_i64().unwrap_or_default();
        if (0..2000).contains(&age)
            && let Some(peer) = self.peers.get_mut(&peer)
            && let Some(tab) = message["tab_id"].as_i64()
        {
            let tab = peer.tabs.entry(tab).or_default();
            let seen = now - Duration::milliseconds(age);
            if tab.input.is_none_or(|previous| seen > previous) {
                tab.input = Some(seen);
            }
        }
    }

    fn typing(&self, profile: &str, now: DateTime<Utc>) -> bool {
        self.peers.values().any(|peer| {
            peer.profile == profile
                && peer.tabs.values().any(|tab| {
                    tab.input
                        .is_some_and(|input| now - input < Duration::seconds(2))
                })
        })
    }

    pub fn submit(
        &mut self,
        db: &mut Connection,
        device: &str,
        candidate: Candidate,
    ) -> rusqlite::Result<Value> {
        self.decide(db, device, candidate, Utc::now(), None)
    }

    pub fn tick(&mut self, db: &mut Connection, device: &str) {
        let now = Utc::now();
        for (deadline, candidate) in std::mem::take(&mut self.deferred) {
            if deadline > now && self.typing(&candidate.profile, now) {
                self.deferred.push((deadline, candidate));
            } else {
                let _ = self.decide(db, device, candidate, now, Some(deadline));
            }
        }
    }

    fn decide(
        &mut self,
        db: &mut Connection,
        device: &str,
        mut candidate: Candidate,
        now: DateTime<Utc>,
        deadline: Option<DateTime<Utc>>,
    ) -> rusqlite::Result<Value> {
        candidate.evidence.sort();
        candidate.evidence.dedup();
        let page = normalize_url(&candidate.page).unwrap_or_default();
        let evidence =
            serde_json::to_string(&candidate.evidence).expect("evidence strings serialize");
        let key = format!("{}|{evidence}", candidate.rule);
        let tx = db.transaction()?;
        for id in &candidate.pages {
            let present: bool = tx.query_row(
                "SELECT EXISTS(SELECT 1 FROM pages WHERE id=?1)",
                [id],
                |row| row.get(0),
            )?;
            if !present {
                return Ok(json!({"type":"decision","outcome":"drop","reason":"no_evidence"}));
            }
        }
        let config = self.soul.rules.get(&candidate.rule);
        let (outcome, reason) = if deadline.is_some_and(|deadline| deadline <= now) {
            ("drop", "stale")
        } else if !RULES.iter().any(|(known, _)| *known == candidate.rule) {
            ("drop", "unknown_rule")
        } else if !config.is_some_and(|rule| rule.enabled) {
            ("drop", "rule_disabled")
        } else if candidate.evidence.is_empty() || candidate.evidence.iter().any(|id| id.trim().is_empty())
            || page.is_empty() || candidate.values.is_empty() {
            ("drop", "no_evidence")
        } else if self.quiet(&candidate.page) {
            ("drop", "quiet_site")
        } else if tx.query_row(
            "SELECT EXISTS(SELECT 1 FROM utterance_log WHERE profile_id=?1 AND page_key=?2 AND outcome IN ('bubble','dot'))",
            (&candidate.profile, &page),
            |row| row.get::<_, bool>(0),
        )? {
            ("drop", "already_on_page")
        } else if tx.query_row(
            "SELECT EXISTS(SELECT 1 FROM utterance_log WHERE evidence_key=?1 AND ts>=?2 AND outcome IN ('bubble','dot'))",
            (&key, timestamp(now - Duration::days(1))),
            |row| row.get::<_, bool>(0),
        )? {
            ("drop", "duplicate")
        } else if self.typing(&candidate.profile, now) {
            ("defer", "typing")
        } else if tx.query_row(
            "SELECT count(*) FROM utterance_log WHERE profile_id=?1 AND ts>=?2 AND outcome='bubble'",
            (&candidate.profile, timestamp(now - Duration::hours(1))),
            |row| row.get::<_, u32>(0),
        )? >= u32::from(self.soul.hourly_cap) {
            ("dot", "hourly_limit")
        } else {
            ("bubble", "ok")
        };
        let deliver = matches!(outcome, "bubble" | "dot");
        let text = if deliver {
            config.and_then(|rule| {
                render(&rule.template, |field| candidate.values.get(field).cloned()).ok()
            })
        } else {
            None
        };
        let (outcome, reason) = if deliver && text.is_none() {
            ("drop", "no_evidence")
        } else {
            (outcome, reason)
        };
        let links = if text.is_some() {
            json!(candidate.links)
        } else {
            json!([])
        };
        let id: i64 = tx.query_row(
            "INSERT INTO utterance_log(ts,device_id,profile_id,page_key,rule,evidence_ids,evidence_key,outcome,reason,text,links)
             VALUES(?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11) RETURNING id",
            (timestamp(now), device, &candidate.profile, &page, &candidate.rule, &evidence, key,
             outcome, reason, &text, links.to_string()),
            |row| row.get(0),
        )?;
        for page_id in &candidate.pages {
            tx.execute(
                "INSERT OR IGNORE INTO utterance_memory VALUES (?1,?2)",
                (id, page_id),
            )?;
        }
        tx.commit()?;
        if outcome == "defer" {
            if self.deferred.len() < 512 {
                self.deferred
                    .push((deadline.unwrap_or(now + Duration::minutes(1)), candidate));
            }
        } else if let Some(text) = &text {
            for peer in self
                .peers
                .values()
                .filter(|peer| peer.profile == candidate.profile)
            {
                for (tab_id, tab) in &peer.tabs {
                    if tab.page == page {
                        let _ = peer.outgoing.try_send(json!({
                            "type": if outcome == "bubble" { "speak" } else { "dot" },
                            "rule":candidate.rule,"tab_id":tab_id,"utterance_id":id,"text":text,"links":links,
                        }));
                    }
                }
            }
        }
        Ok(json!({"type":"decision","outcome":outcome,"reason":reason,"utterance_id":id}))
    }

    fn quiet(&self, page: &str) -> bool {
        let address = Url::parse(page).ok();
        address
            .as_ref()
            .and_then(Url::host_str)
            .is_some_and(|host| {
                let host = host.trim_end_matches('.');
                self.soul.quiet_sites.iter().any(|suffix| {
                    host == suffix
                        || host
                            .strip_suffix(suffix)
                            .is_some_and(|prefix| prefix.ends_with('.'))
                })
            })
    }
}

pub fn date_and_minutes(at: &str, dwell_ms: i64) -> Option<(String, String)> {
    let last = DateTime::parse_from_rfc3339(at).ok()?.with_timezone(&Local);
    let days = (Local::now().date_naive() - last.date_naive()).num_days();
    let when = match days {
        ..=0 => "오늘".into(),
        1 => "어제".into(),
        days => format!("{days}일 전"),
    };
    Some((
        when,
        ((dwell_ms as f64 / 60_000.0).round_ties_even() as i64)
            .max(1)
            .to_string(),
    ))
}

pub fn wiki_notice(
    db: &Connection,
    profile: &str,
    page: &str,
) -> rusqlite::Result<Option<Candidate>> {
    let Some(key) = normalize_url(page) else {
        return Ok(None);
    };
    let latest = db
        .query_row(
            "SELECT p.id,p.url,p.title,w.sentence FROM wiki_sentences w
         JOIN pages p ON p.id=w.page_id
         WHERE p.page_key=?1 AND instr(p.body,w.source_excerpt)>0 ORDER BY w.id DESC LIMIT 1",
            [key],
            |row| {
                Ok((
                    row.get::<_, i64>(0)?,
                    row.get::<_, String>(1)?,
                    row.get::<_, String>(2)?,
                    row.get::<_, String>(3)?,
                ))
            },
        )
        .optional()?;
    Ok(latest.map(|(id, url, title, sentence)| {
        let digest = format!("{:x}", Sha256::digest(sentence.as_bytes()));
        Candidate {
            rule: "wiki_updated".into(),
            profile: profile.into(),
            page: page.into(),
            evidence: vec![format!("wiki:{id}:{}", &digest[..16])],
            values: BTreeMap::from([("topic", title.clone())]),
            links: vec![Link { url, title }],
            pages: vec![id],
        }
    }))
}

pub fn previous(db: &Connection, profile: &str, page: &str) -> rusqlite::Result<Option<Candidate>> {
    let canonical = normalize_url(page).unwrap_or_default();
    let saved = db
        .query_row(
            "SELECT p.id,v.id,p.url,p.title,COALESCE(profiles.name,v.profile_id),v.recorded_at,
                json_extract(v.reading,'$.dwell_ms')
         FROM pages p JOIN page_visits v ON v.page_id=p.id
         LEFT JOIN profiles ON profiles.profile_id=v.profile_id
         WHERE p.page_key=?1 AND json_extract(v.reading,'$.dwell_ms')>=30000
         ORDER BY v.recorded_at DESC,v.id DESC LIMIT 1",
            [canonical],
            |row| {
                Ok((
                    row.get::<_, i64>(0)?,
                    row.get::<_, i64>(1)?,
                    Link {
                        url: row.get(2)?,
                        title: row.get(3)?,
                    },
                    row.get::<_, String>(4)?,
                    row.get::<_, String>(5)?,
                    row.get::<_, i64>(6)?,
                ))
            },
        )
        .optional()?;
    Ok(saved.and_then(|(id, visit, link, name, time, dwell)| {
        let (when, minutes) = date_and_minutes(&time, dwell)?;
        Some(Candidate {
            rule: "revisit".into(),
            profile: profile.into(),
            page: page.into(),
            evidence: vec![format!("visit:{visit}")],
            values: BTreeMap::from([("when", when), ("profile_name", name), ("minutes", minutes)]),
            links: vec![link],
            pages: vec![id],
        })
    }))
}

pub fn related(
    reader: &MemoryStore,
    profile: &str,
    page: &str,
) -> rusqlite::Result<Option<Candidate>> {
    let since = timestamp(Utc::now() - Duration::days(30));
    let Some((current, results)) = reader.related(page, &since)? else {
        return Ok(None);
    };
    let values = BTreeMap::from([("count", results.len().to_string())]);
    let mut pages = vec![current];
    let mut links = Vec::with_capacity(results.len());
    let mut evidence = Vec::with_capacity(results.len());
    for hit in results {
        pages.push(hit.id);
        links.push(Link {
            url: hit.url,
            title: hit.title,
        });
        evidence.push(format!("page:{}", hit.id));
    }
    Ok(Some(Candidate {
        rule: "related_pages".into(),
        profile: profile.into(),
        page: page.into(),
        evidence,
        values,
        links,
        pages,
    }))
}

pub fn feed_ready(
    db: &Connection,
    profile: &str,
    page: &str,
) -> rusqlite::Result<Option<Candidate>> {
    if !Url::parse(page)
        .is_ok_and(|page| page.host_str() == Some("www.youtube.com") && page.path() == "/")
    {
        return Ok(None);
    }
    let now = Utc::now().timestamp();
    let first = db.query_row("SELECT min(seen_at) FROM feed_events", [], |row| {
        row.get::<_, Option<i64>>(0)
    })?;
    let Some(first) = first else {
        return Ok(None);
    };
    let span = 7 * 24 * 3600;
    let weeks = (now - first) / span;
    if weeks < 1 {
        return Ok(None);
    }
    let anchor = db.query_row(
        "SELECT id FROM feed_events WHERE seen_at>=?1 AND seen_at<=?2 ORDER BY seen_at,id LIMIT 1",
        (now - span, now), |row| row.get::<_, String>(0),
    ).optional()?;
    Ok(anchor.map(|id| Candidate {
        rule: "feed_ready".into(),
        profile: profile.into(),
        page: page.into(),
        evidence: vec![format!("feed:{first}:{weeks}:{id}")],
        values: BTreeMap::from([("period", "최근 7일".into())]),
        links: vec![Link {
            url: page.into(),
            title: "YouTube".into(),
        }],
        pages: Vec::new(),
    }))
}

pub fn mark_shown(db: &Connection, profile: &str, message: &Value) -> rusqlite::Result<()> {
    if let Some(id) = message["utterance_id"].as_i64() {
        db.execute(
            "UPDATE utterance_log SET shown_at=COALESCE(shown_at,?3) WHERE id=?1 AND profile_id=?2 AND outcome IN ('bubble','dot')",
            (id, profile, timestamp(Utc::now())),
        )?;
    }
    Ok(())
}

pub fn log(db: &Connection, profile: &str, request: &Value) -> rusqlite::Result<Value> {
    let ids: HashSet<_> = request["ids"]
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(Value::as_i64)
        .take(500)
        .collect();
    let wanted = json!(ids).to_string();
    let limit = request["limit"].as_i64().unwrap_or(50).clamp(0, 500);
    let mut statement = db.prepare(
        "SELECT id,ts,rule,evidence_ids,outcome,reason,text,links,shown_at
         FROM utterance_log WHERE profile_id=?1 AND
         (id IN (SELECT value FROM json_each(?2)) OR id IN (
           SELECT id FROM utterance_log WHERE profile_id=?1 ORDER BY id DESC LIMIT ?3
         )) ORDER BY id DESC",
    )?;
    let mut rows = statement.query((profile, wanted, limit))?;
    let mut picked = Vec::new();
    let mut recent = Vec::new();
    let mut budget = 850_000;
    let mut truncated = false;
    while let Some(row) = rows.next()? {
        let id: i64 = row.get(0)?;
        let evidence: String = row.get(3)?;
        let links: String = row.get(7)?;
        let item = json!({
            "id":id,"ts":row.get::<_,String>(1)?,"rule":row.get::<_,String>(2)?,
            "evidence_ids":serde_json::from_str::<Value>(&evidence).unwrap_or(json!([])),
            "outcome":row.get::<_,String>(4)?,"reason":row.get::<_,String>(5)?,"text":row.get::<_,Option<String>>(6)?,
            "links":serde_json::from_str::<Value>(&links).unwrap_or(json!([])),
            "shown_at":row.get::<_,Option<String>>(8)?,"picked":ids.contains(&id),
        });
        let required = item.to_string().len() + 1;
        if required > budget {
            truncated = true;
            continue;
        }
        budget -= required;
        if ids.contains(&id) {
            picked.push(item);
        } else {
            recent.push(item);
        }
    }
    picked.extend(recent);
    Ok(json!({"type":"log","req_id":request["req_id"],"rows":picked,"truncated":truncated}))
}
