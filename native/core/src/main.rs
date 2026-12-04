use chrono::{SecondsFormat, Utc};
use fs2::FileExt;
use mib_core::capture::Observation;
use mib_core::embedding::{Index, Model, SWIFT_MODEL_REVISION};
use mib_core::store::MemoryStore;
use mib_core::wire::{PROTOCOL, read_frame, send_frame};
use serde_json::{Value, json};
use std::collections::HashMap;
use std::env;
use std::fs::{self, OpenOptions, Permissions};
use std::io::{self, Read};
use std::os::unix::fs::{OpenOptionsExt, PermissionsExt};
use std::os::unix::net::{UnixListener, UnixStream};
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::{Arc, Mutex};
use std::thread;
use uuid::Uuid;

const VERSION: &str = env!("CARGO_PKG_VERSION");
const BUSY: u8 = 3;

struct Core {
    memory: Option<MemoryStore>,
    index: Option<Arc<Index>>,
    connections: HashMap<String, (String, usize)>,
    device: String,
}

impl Core {
    fn status(&self) -> Value {
        let profiles = self.profiles();
        json!({
            "type": "status", "profiles": profiles, "soul_name": "보리", "soul_version": "unconfigured",
            "soul_error": null, "protocol": PROTOCOL, "version": VERSION,
            "memory_available": self.memory.is_some(),
            "embedding_pending": self.memory.as_ref().and_then(|memory| memory.pending_count().ok()),
        })
    }

    fn profiles(&self) -> Vec<Value> {
        let mut profiles = Vec::new();
        if let Some(memory) = &self.memory
            && let Ok(mut statement) = memory
                .connection()
                .prepare("SELECT profile_id, name FROM profiles ORDER BY first_seen, profile_id")
            && let Ok(rows) = statement.query_map([], |row| {
                Ok((row.get::<_, String>(0)?, row.get::<_, String>(1)?))
            })
        {
            profiles.extend(rows.filter_map(Result::ok).map(|(id, name)| {
                json!({"profile_name": name, "connected": self.connections.contains_key(&id), "profile_id": id})
            }));
        }
        if self.memory.is_none() {
            profiles.extend(self.connections.iter().map(|(id, (name, _))| {
                json!({"profile_id": id, "profile_name": name, "connected": true})
            }));
        }
        profiles
    }

    fn update_profile(&self, identifier: &str, name: &str) -> rusqlite::Result<()> {
        if let Some(memory) = &self.memory {
            let timestamp = Utc::now().to_rfc3339_opts(SecondsFormat::Micros, false);
            memory.connection().execute(
                "INSERT INTO profiles(profile_id,name,device_id,first_seen,last_seen) VALUES (?1,?2,?3,?4,?4)
                 ON CONFLICT(profile_id) DO UPDATE SET name=excluded.name, device_id=excluded.device_id,
                 last_seen=excluded.last_seen",
                (identifier, name, &self.device, timestamp),
            )?;
        }
        Ok(())
    }

    fn connect_profile(&mut self, identifier: &str, name: &str) -> io::Result<()> {
        self.update_profile(identifier, name)
            .map_err(io::Error::other)?;
        let connection = self
            .connections
            .entry(identifier.into())
            .or_insert((name.into(), 0));
        connection.0 = name.into();
        connection.1 += 1;
        Ok(())
    }

    fn disconnect_profile(&mut self, identifier: &str) {
        if let Some((_, count)) = self.connections.get_mut(identifier) {
            *count -= 1;
            if *count == 0 {
                self.connections.remove(identifier);
            }
        }
    }

    fn memory_reply(&mut self, profile: &str, kind: &str, message: &Value) -> Value {
        let Some(request) = message["req_id"]
            .as_str()
            .filter(|id| !id.is_empty() && id.len() <= 64)
        else {
            return json!({"type": "memory_error", "code": "bad_request"});
        };
        let error = |code| json!({"type": "memory_error", "req_id": request, "code": code});
        let Some(memory) = &mut self.memory else {
            return error("memory_unavailable");
        };
        match kind {
            "save_page" => {
                let fields = (
                    message["url"].as_str(),
                    message["title"].as_str(),
                    message["body"].as_str(),
                );
                let (Some(url), Some(title), Some(body)) = fields else {
                    return error("bad_capture");
                };
                let observation = Observation::from_message(message);
                match memory.save(url, title, body, profile, &observation) {
                    Ok(Some(page)) => {
                        json!({"type": "memory_saved", "req_id": request, "page_id": page})
                    }
                    Ok(None) => error("capture_excluded"),
                    Err(_) => error("memory_unavailable"),
                }
            }
            "search_memory" => {
                let Some(query) = message["query"]
                    .as_str()
                    .map(str::trim)
                    .filter(|query| !query.is_empty() && query.chars().count() <= 500)
                else {
                    return error("bad_query");
                };
                match message["mode"].as_str().unwrap_or("keyword") {
                    "keyword" => match memory.keywords(query) {
                        Ok(results) => {
                            json!({"type": "memory_results", "req_id": request, "results": results})
                        }
                        Err(_) => error("memory_unavailable"),
                    },
                    "meaning" | "image" => error("meaning_unavailable"),
                    _ => error("bad_request"),
                }
            }
            "import_history" => {
                let Some(items) = message["pages"]
                    .as_array()
                    .filter(|items| items.len() <= 25)
                else {
                    return error("bad_request");
                };
                let pages = items
                    .iter()
                    .filter_map(|entry| {
                        Some((
                            entry["url"].as_str()?.to_owned(),
                            entry["title"].as_str()?.to_owned(),
                        ))
                    })
                    .collect::<Vec<_>>();
                match memory.import_history(&pages, profile) {
                    Ok(added) => json!({"type":"memory_imported","req_id":request,"added":added}),
                    Err(_) => error("memory_unavailable"),
                }
            }
            "delete_memory" => {
                let fields = (message["page_id"].as_i64(), message["url"].as_str());
                let (Some(page), Some(url)) = fields else {
                    return error("bad_request");
                };
                match memory.delete(page, url) {
                    Ok(_) => json!({"type": "memory_deleted", "req_id": request, "page_id": page}),
                    Err(_) => error("memory_unavailable"),
                }
            }
            _ => error("bad_request"),
        }
    }
}

fn session(mut stream: UnixStream, core: &Mutex<Core>) -> io::Result<()> {
    let Some(hello) = read_frame(&mut stream)? else {
        return Ok(());
    };
    if hello["type"] != "hello" || hello["protocol"].as_u64() != Some(PROTOCOL) {
        return send_frame(
            &mut stream,
            &json!({
                "type":"error", "code":"protocol_mismatch", "message":"Memex expects protocol 1 and a hello",
            }),
        );
    }
    if hello["client"] == "cli" {
        while let Some(request) = read_frame(&mut stream)? {
            if request["type"] == "status" {
                let status = core
                    .lock()
                    .map_err(|_| io::Error::other("core lock poisoned"))?
                    .status();
                send_frame(&mut stream, &status)?;
            }
        }
        return Ok(());
    }
    let (Some(identifier), Some("extension")) =
        (hello["profile_id"].as_str(), hello["client"].as_str())
    else {
        return send_frame(
            &mut stream,
            &json!({"type":"error","code":"bad_hello","message":"profile_id is required"}),
        );
    };
    if identifier.is_empty() {
        return send_frame(
            &mut stream,
            &json!({"type":"error","code":"bad_hello","message":"profile_id is required"}),
        );
    }
    let name = hello["profile_name"]
        .as_str()
        .filter(|name| !name.is_empty())
        .unwrap_or(identifier);
    let device = {
        let mut core = core
            .lock()
            .map_err(|_| io::Error::other("core lock poisoned"))?;
        core.connect_profile(identifier, name)?;
        core.device.clone()
    };

    let result = extension_roundtrip(&mut stream, core, identifier, &device);
    if let Ok(mut core) = core.lock() {
        core.disconnect_profile(identifier);
    }
    result
}

fn semantic_search(core: &Mutex<Core>, message: &Value, images: bool) -> Value {
    let error = |code| json!({"type":"memory_error", "req_id": message["req_id"], "code": code});
    let Some(request) = message["req_id"]
        .as_str()
        .filter(|id| !id.is_empty() && id.len() <= 64)
    else {
        return json!({"type":"memory_error", "code":"bad_request"});
    };
    let Some(query) = message["query"]
        .as_str()
        .map(str::trim)
        .filter(|text| !text.is_empty() && text.chars().count() <= 500)
    else {
        return error("bad_query");
    };
    let (reader, index) = {
        let Ok(state) = core.lock() else {
            return error("memory_unavailable");
        };
        let Some(memory) = &state.memory else {
            return error("memory_unavailable");
        };
        let Some(index) = state.index.clone() else {
            return error("meaning_unavailable");
        };
        if memory.pending_count().is_ok_and(|count| count > 0) {
            return error("meaning_indexing");
        }
        let Ok(reader) = memory.open_reader() else {
            return error("memory_unavailable");
        };
        (reader, index)
    };

    let Ok(vector) = index.search_vector(query) else {
        return error("meaning_unavailable");
    };
    let mut rows = if images {
        let Ok(hits) = reader.images(&vector) else {
            return error("memory_unavailable");
        };
        hits.into_iter()
            .map(|row| (row.page.clone(), json!(row)))
            .collect::<Vec<_>>()
    } else {
        let Ok(hits) = reader.meaning(&vector) else {
            return error("memory_unavailable");
        };
        hits.into_iter()
            .map(|row| (row.clone(), json!(row)))
            .collect::<Vec<_>>()
    };
    let Ok(current) = core.lock() else {
        return error("memory_unavailable");
    };
    let Some(memory) = &current.memory else {
        return error("memory_unavailable");
    };
    rows.retain(|(hit, _)| memory.exists(hit).unwrap_or(false));
    let results = rows
        .into_iter()
        .map(|(_, result)| result)
        .collect::<Vec<_>>();
    json!({"type":"memory_results","req_id":request,"results":results})
}

fn extension_roundtrip(
    stream: &mut UnixStream,
    core: &Mutex<Core>,
    profile: &str,
    device: &str,
) -> io::Result<()> {
    send_frame(
        stream,
        &json!({"type":"welcome","device_id":device,"soul_name":"보리","protocol":PROTOCOL}),
    )?;
    send_frame(
        stream,
        &json!({"type":"cat_state","tab_id":null,"state":"idle"}),
    )?;
    while let Some(message) = read_frame(stream)? {
        let Some(kind) = message["type"].as_str() else {
            continue;
        };
        if kind == "search_memory"
            && let Some(mode @ ("meaning" | "image")) = message["mode"].as_str()
        {
            send_frame(stream, &semantic_search(core, &message, mode == "image"))?;
            continue;
        }
        let mut shared = core
            .lock()
            .map_err(|_| io::Error::other("core lock poisoned"))?;
        let reply = match kind {
            "save_page" | "search_memory" | "delete_memory" | "import_history" => {
                Some(shared.memory_reply(profile, kind, &message))
            }
            "get_log" => Some(json!({"type":"log","req_id":message["req_id"],"rows":[]})),
            "set_profile_name" => {
                if let Some(name) = message["profile_name"]
                    .as_str()
                    .map(str::trim)
                    .filter(|name| !name.is_empty())
                {
                    shared
                        .update_profile(profile, name)
                        .map_err(io::Error::other)?;
                    if let Some((current, _)) = shared.connections.get_mut(profile) {
                        *current = name.into();
                    }
                }
                None
            }
            _ => None,
        };
        if matches!(kind, "save_page" | "import_history")
            && let Some(index) = &shared.index
        {
            index.wake();
        }
        drop(shared);
        if let Some(reply) = reply {
            send_frame(stream, &reply)?;
        }
    }
    Ok(())
}

fn device_id(home: &Path) -> io::Result<String> {
    let path = home.join("device_id");
    if let Ok(value) = fs::read_to_string(&path)
        && !value.trim().is_empty()
    {
        return Ok(value.trim().into());
    }
    let device = Uuid::new_v4().simple().to_string();
    fs::write(path, format!("{device}\n"))?;
    Ok(device)
}

fn run(home: PathBuf, key: Option<[u8; 32]>) -> io::Result<ExitCode> {
    fs::create_dir_all(&home)?;
    fs::set_permissions(&home, Permissions::from_mode(0o700))?;
    let lock = OpenOptions::new()
        .create(true)
        .write(true)
        .truncate(false)
        .mode(0o600)
        .open(home.join("core.lock"))?;
    if let Err(error) = FileExt::try_lock_exclusive(&lock) {
        if error.kind() == io::ErrorKind::WouldBlock {
            return Ok(ExitCode::from(BUSY));
        }
        return Err(error);
    }
    let path = home.join("core.sock");
    match fs::remove_file(&path) {
        Ok(()) => {}
        Err(error) if error.kind() == io::ErrorKind::NotFound => {}
        Err(error) => return Err(error),
    }
    let device = device_id(&home)?;
    let mut memory = key.and_then(|key| MemoryStore::open(&home.join("memory.sqlite3"), key).ok());
    let index = if let Some(store) = &mut memory
        && let Some(model) = Model::discover(&home)
    {
        store
            .prepare_model(SWIFT_MODEL_REVISION)
            .map_err(io::Error::other)?;
        Some(Arc::new(Index::new(model)))
    } else {
        None
    };
    let core = Arc::new(Mutex::new(Core {
        memory,
        index: index.clone(),
        connections: HashMap::new(),
        device,
    }));
    if let Some(index) = index {
        index.start(core.clone(), |core| core.memory.as_mut());
    }
    let listener = UnixListener::bind(&path)?;
    fs::set_permissions(&path, Permissions::from_mode(0o600))?;
    for stream in listener.incoming() {
        let stream = stream?;
        let core = Arc::clone(&core);
        thread::spawn(move || {
            let _ = session(stream, &core);
        });
    }
    Ok(ExitCode::SUCCESS)
}

fn main() -> ExitCode {
    let args: Vec<_> = env::args().skip(1).collect();
    let key = match args
        .iter()
        .map(String::as_str)
        .collect::<Vec<_>>()
        .as_slice()
    {
        ["run"] => None,
        ["run", "--memory-key-stdin"] => {
            let mut key = [0u8; 32];
            if io::stdin().read_exact(&mut key).is_err() {
                eprintln!("expected a 32-byte memory key");
                return ExitCode::from(2);
            }
            Some(key)
        }
        _ => {
            eprintln!("usage: mib-core run [--memory-key-stdin]");
            return ExitCode::from(2);
        }
    };
    let home = env::var_os("MIB_HOME")
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
        .or_else(|| {
            env::var_os("HOME").map(|value| {
                PathBuf::from(value).join("Library/Application Support/MemexInBrowser")
            })
        });
    let Some(home) = home else {
        return ExitCode::FAILURE;
    };
    match run(home, key) {
        Ok(status) => status,
        Err(error) => {
            eprintln!("Memex core could not start: {}", error.kind());
            ExitCode::FAILURE
        }
    }
}
