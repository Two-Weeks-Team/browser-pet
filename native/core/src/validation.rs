use crate::StoreResult;
use chrono::DateTime;
use rusqlite::{Connection, OptionalExtension, params};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::fs::{self, File, OpenOptions};
use std::io::{BufRead, BufReader, Read, Write};
use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt};
use std::path::{Component, Path, PathBuf};
use std::time::{Duration, Instant, SystemTime};
use uuid::Uuid;

const MIN_ACCEPTANCE_MS: u64 = 120 * 60 * 1000;
pub const MAX_RUN_MS: u64 = 180 * 60 * 1000;
const MAX_EVENT_BYTES: usize = 24 * 1024;
const MAX_EVENTS: usize = 250;

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub struct Event {
    pub run_id: String,
    pub sequence: u32,
    pub time: String,
    pub elapsed_ms: u64,
    #[serde(flatten)]
    pub kind: Kind,
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum Kind {
    Started {
        objective: String,
        candidate: String,
        version: String,
        profile: String,
        checks: Vec<String>,
        limit_ms: u64,
        mode: String,
    },
    StepStarted {
        check: String,
        action: String,
    },
    Progress {
        check: String,
        observation: String,
    },
    StepFinished {
        check: String,
        outcome: String,
        expected: String,
        observed: String,
        evidence: String,
    },
    Finished {
        reason: String,
        report: String,
        proposal: Option<Proposal>,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub struct Proposal {
    pub check: String,
    pub action: String,
}

#[derive(Default)]
struct Projection {
    active_ms: u64,
    finished: Option<String>,
    current: Option<(String, u64)>,
    outcomes: BTreeMap<String, String>,
}

fn valid_text(value: &str, max: usize) -> bool {
    !value.trim().is_empty() && value.len() <= max && !value.contains('\0')
}

pub fn valid_evidence(reference: &str) -> bool {
    valid_text(reference, 256)
        && Path::new(reference)
            .components()
            .all(|part| matches!(part, Component::Normal(_)))
}

fn project(events: &[Event]) -> StoreResult<Projection> {
    let Some(Event {
        kind:
            Kind::Started {
                objective,
                candidate,
                version,
                profile,
                checks,
                limit_ms,
                mode,
            },
        ..
    }) = events.first()
    else {
        return Err("a validation run starts with an approved plan".into());
    };
    if !valid_text(objective, 300)
        || !valid_text(version, 40)
        || !valid_text(profile, 120)
        || candidate.len() != 40
        || !candidate.bytes().all(|byte| byte.is_ascii_hexdigit())
        || !matches!(mode.as_str(), "regression" | "acceptance")
        || *limit_ms == 0
        || *limit_ms > MAX_RUN_MS
        || (mode == "acceptance" && (*limit_ms < MIN_ACCEPTANCE_MS || checks.len() != 9))
        || checks.is_empty()
        || checks.len() > 30
        || checks.iter().any(|check| !valid_text(check, 64))
        || checks
            .iter()
            .enumerate()
            .any(|(index, check)| checks[..index].contains(check))
    {
        return Err("invalid plan in validation journal".into());
    }
    let mut previous = 0;
    let mut projection = Projection::default();
    for (index, event) in events.iter().enumerate() {
        if event.sequence as usize != index + 1
            || event.run_id != events[0].run_id
            || event.elapsed_ms < previous
            || DateTime::parse_from_rfc3339(&event.time).is_err()
            || projection.finished.is_some()
        {
            return Err("out-of-order validation events".into());
        }
        previous = event.elapsed_ms;
        match &event.kind {
            Kind::Started { .. } if index == 0 && event.elapsed_ms == 0 => {}
            Kind::StepStarted { check, action }
                if projection.current.is_none()
                    && checks.contains(check)
                    && !projection.outcomes.contains_key(check)
                    && valid_text(action, 800) =>
            {
                projection.current = Some((check.clone(), event.elapsed_ms));
            }
            Kind::Progress { check, observation }
                if projection
                    .current
                    .as_ref()
                    .is_some_and(|(name, _)| name == check)
                    && valid_text(observation, 800) => {}
            Kind::StepFinished {
                check,
                outcome,
                expected,
                observed,
                evidence,
            } if matches!(
                outcome.as_str(),
                "passed" | "failed" | "stopped" | "interrupted" | "deadline"
            ) && valid_text(expected, 1200)
                && valid_text(observed, 1200)
                && valid_evidence(evidence) =>
            {
                let Some((name, started)) = projection.current.take() else {
                    return Err("validation finished a step that was not started".into());
                };
                if name != *check {
                    return Err("validation finished a different step".into());
                }
                // Steps do not overlap. The sum is the union of their monotonic intervals.
                projection.active_ms += event.elapsed_ms - started;
                projection.outcomes.insert(check.clone(), outcome.clone());
            }
            Kind::Finished {
                reason,
                report,
                proposal,
            } if projection.current.is_none()
                && matches!(
                    reason.as_str(),
                    "complete" | "stopped" | "interrupted" | "deadline" | "error"
                )
                && valid_text(report, 3000)
                && (reason != "complete" || projection.outcomes.len() == checks.len())
                && proposal.as_ref().is_none_or(|proposal| {
                    projection.outcomes.contains_key(&proposal.check)
                        && valid_text(&proposal.action, 1200)
                }) =>
            {
                projection.finished = Some(reason.clone());
            }
            _ => return Err("invalid validation state transition".into()),
        }
    }
    Ok(projection)
}

pub fn directory(home: &Path, id: Uuid) -> PathBuf {
    home.join("validation").join(id.to_string())
}

pub struct Journal {
    file: File,
    events: Vec<Event>,
}

impl Journal {
    pub fn create(home: &Path, id: Uuid) -> StoreResult<Self> {
        let path = directory(home, id);
        fs::DirBuilder::new()
            .recursive(true)
            .mode(0o700)
            .create(path.parent().unwrap())?;
        fs::DirBuilder::new().mode(0o700).create(&path)?;
        let file = OpenOptions::new()
            .create_new(true)
            .append(true)
            .mode(0o600)
            .open(path.join("journal.ndjson"))?;
        Ok(Self {
            file,
            events: Vec::new(),
        })
    }

    pub fn append(&mut self, event: Event) -> StoreResult<()> {
        if self.events.len() >= MAX_EVENTS {
            return Err("validation journal is full".into());
        }
        self.events.push(event);
        let result = project(&self.events).and_then(|_| {
            let mut line = serde_json::to_vec(self.events.last().unwrap())?;
            line.push(b'\n');
            if line.len() > MAX_EVENT_BYTES {
                return Err("validation event is too large".into());
            }
            self.file.write_all(&line)?;
            self.file.sync_data()?;
            Ok(())
        });
        if result.is_err() {
            self.events.pop();
        }
        result
    }
}

fn read_journal(home: &Path, id: Uuid) -> StoreResult<Option<Vec<Event>>> {
    let directory = directory(home, id);
    let path = directory.join("journal.ndjson");
    let metadata = match fs::symlink_metadata(&path) {
        Ok(metadata) => metadata,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(None),
        Err(error) => return Err(error.into()),
    };
    if !metadata.is_file()
        || !fs::symlink_metadata(&directory)?.is_dir()
        || !fs::symlink_metadata(home.join("validation"))?.is_dir()
    {
        return Err("validation journal must live in the local run directory".into());
    }
    let mut file = BufReader::new(File::open(path)?);
    let mut buffer = Vec::new();
    let mut events = Vec::new();
    let run_id = id.to_string();
    loop {
        buffer.clear();
        (&mut file)
            .take((MAX_EVENT_BYTES + 1) as u64)
            .read_until(b'\n', &mut buffer)?;
        if buffer.len() > MAX_EVENT_BYTES {
            return Err("validation journal is too large".into());
        }
        // An active writer can be between the first byte and the final newline.
        if !buffer.ends_with(b"\n") {
            break;
        }
        if events.len() == MAX_EVENTS {
            return Err("validation journal is too large".into());
        }
        let event: Event = serde_json::from_slice(&buffer)?;
        if event.run_id != run_id {
            return Err("validation journal belongs to a different run".into());
        }
        events.push(event);
    }
    Ok((!events.is_empty()).then_some(events))
}

pub fn replay(db: &mut Connection, home: &Path, id: Uuid) -> StoreResult<()> {
    let Some(events) = read_journal(home, id)? else {
        return Ok(());
    };
    let projection = project(&events)?;
    let Kind::Started {
        objective,
        candidate,
        version,
        profile,
        checks,
        limit_ms,
        mode,
    } = &events[0].kind
    else {
        unreachable!()
    };
    let finish = events.last().unwrap();
    let state = projection.finished.as_deref().unwrap_or("running");
    let accepted = mode == "acceptance"
        && state == "complete"
        && projection.active_ms >= MIN_ACCEPTANCE_MS
        && finish.elapsed_ms <= *limit_ms
        && projection
            .outcomes
            .values()
            .all(|outcome| outcome == "passed")
        && matches!(
            &finish.kind,
            Kind::Finished {
                proposal: Some(_),
                ..
            }
        );
    let summary = json!({
        "record_id":format!("run:{id}"), "run_id":id.to_string(), "objective":objective, "candidate":candidate,
        "version":version, "profile":profile, "mode":mode, "checks":checks, "limit_ms":limit_ms,
        "started_at":events[0].time, "time":finish.time, "elapsed_ms":finish.elapsed_ms, "active_ms":projection.active_ms,
        "state":state, "outcomes":projection.outcomes, "current":projection.current.map(|(check,_)| check),
        "acceptance_passed":accepted
    });
    let tx = db.transaction()?;
    let latest: u32 = tx.query_row(
        "SELECT coalesce(max(sequence),0) FROM validation_events WHERE run_id=?1",
        [id.to_string()],
        |row| row.get(0),
    )?;
    if latest as usize > events.len() {
        return Err("validation journal lost a previously imported event".into());
    }
    let search_text = serde_json::to_string(&events)?;
    tx.execute(
        "INSERT INTO validation_runs(id,objective,candidate,started_at,state,summary,search_text)
         VALUES (?1,?2,?3,?4,?5,?6,?7)
         ON CONFLICT(id) DO UPDATE SET state=excluded.state,summary=excluded.summary,search_text=excluded.search_text",
        params![id.to_string(),objective,candidate,events[0].time,state,summary.to_string(),search_text],
    )?;
    for event in events {
        let data = serde_json::to_string(&event)?;
        if event.sequence <= latest {
            let prior: String = tx.query_row(
                "SELECT data FROM validation_events WHERE run_id=?1 AND sequence=?2",
                params![id.to_string(), event.sequence],
                |row| row.get(0),
            )?;
            if prior != data {
                return Err("validation journal changed a committed event".into());
            }
        } else {
            tx.execute(
                "INSERT INTO validation_events(run_id,sequence,data) VALUES(?1,?2,?3)",
                params![id.to_string(), event.sequence, data],
            )?;
        }
    }
    tx.commit()?;
    Ok(())
}

pub fn record(db: &Connection, id: &str) -> rusqlite::Result<Option<Value>> {
    let summary: Option<String> = db
        .query_row(
            "SELECT summary FROM validation_runs WHERE id=?1",
            [id],
            |row| row.get(0),
        )
        .optional()?;
    let Some(summary) = summary else {
        return Ok(None);
    };
    let mut summary: Value =
        serde_json::from_str(&summary).map_err(|_| rusqlite::Error::InvalidQuery)?;
    let mut query =
        db.prepare("SELECT data FROM validation_events WHERE run_id=?1 ORDER BY sequence")?;
    let events = query
        .query_map([id], |row| {
            let event: String = row.get(0)?;
            serde_json::from_str::<Value>(&event).map_err(|_| rusqlite::Error::InvalidQuery)
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    summary["events"] = json!(events);
    Ok(Some(summary))
}

pub fn recent(db: &Connection) -> rusqlite::Result<Vec<Value>> {
    let mut query =
        db.prepare("SELECT summary FROM validation_runs ORDER BY started_at DESC,id LIMIT 30")?;
    query
        .query_map([], |row| {
            let json: String = row.get(0)?;
            serde_json::from_str(&json).map_err(|_| rusqlite::Error::InvalidQuery)
        })?
        .collect()
}

#[derive(Default)]
pub struct Ingestion {
    last: Option<Instant>,
    seen: BTreeMap<Uuid, (u64, SystemTime)>,
}

impl Ingestion {
    pub fn tick(&mut self, db: &mut Connection, home: &Path) {
        let now = Instant::now();
        if self
            .last
            .is_some_and(|last| now.duration_since(last) < Duration::from_secs(2))
        {
            return;
        }
        self.last = Some(now);
        let directory = home.join("validation");
        if !fs::symlink_metadata(&directory).is_ok_and(|metadata| metadata.is_dir()) {
            return;
        }
        let Ok(entries) = fs::read_dir(&directory) else {
            return;
        };
        for entry in entries.flatten() {
            let name = entry.file_name();
            let Some(id) = name.to_str().and_then(|name| Uuid::parse_str(name).ok()) else {
                continue;
            };
            let Ok(metadata) = fs::symlink_metadata(entry.path().join("journal.ndjson")) else {
                continue;
            };
            let Ok(modified) = metadata.modified() else {
                continue;
            };
            let signature = (metadata.len(), modified);
            if self.seen.get(&id) != Some(&signature) && replay(db, home, id).is_ok() {
                self.seen.insert(id, signature);
            }
        }
    }
}
