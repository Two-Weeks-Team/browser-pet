use crate::store::{DIMENSIONS, MemoryStore, Pending};
use crate::wiki::ScreeningSubjects;
use crate::wire::{read_frame, send_frame};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::env;
use std::fs::File;
use std::io;
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::sync::{Arc, Condvar, Mutex};
use std::thread;

pub const SWIFT_MODEL_REVISION: &str = "embeddinggemma-2-8bit-7505ef2-swift-3.33.0-image70";

fn verify_assets(directory: &Path, checksums: &str) -> bool {
    checksums.lines().all(|line| {
        let (expected, name) = line
            .split_once("  ")
            .expect("checksum line contains a filename");
        let Ok(mut file) = File::open(directory.join(name)) else {
            return false;
        };
        let mut hash = Sha256::new();
        io::copy(&mut file, &mut hash).is_ok() && format!("{:x}", hash.finalize()) == expected
    })
}

struct ModelProcess {
    child: Child,
    input: ChildStdin,
    output: ChildStdout,
}

impl Drop for ModelProcess {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

pub struct Model {
    executable: PathBuf,
    directory: PathBuf,
    wiki: bool,
    process: Option<ModelProcess>,
}

impl Model {
    pub fn discover(home: &Path) -> Option<Self> {
        let executable = env::var_os("MIB_MODEL_BRIDGE")
            .map(PathBuf::from)
            .or_else(|| {
                env::current_exe()
                    .ok()
                    .map(|file| file.with_file_name("mib-model"))
            })?;
        let directory = env::var_os("MIB_EMBEDDING_MODEL_PATH")
            .map(PathBuf::from)
            .unwrap_or_else(|| home.join("models/embeddinggemma-2-8bit-image70"));
        if !executable.is_file()
            || !verify_assets(
                &directory,
                include_str!("../../model-assets/embeddinggemma.sha256"),
            )
        {
            return None;
        }
        Some(Self {
            executable,
            directory,
            wiki: false,
            process: None,
        })
    }

    pub fn discover_wiki(home: &Path) -> Option<Self> {
        let executable = env::var_os("MIB_MODEL_BRIDGE")
            .map(PathBuf::from)
            .or_else(|| {
                env::current_exe()
                    .ok()
                    .map(|file| file.with_file_name("mib-model"))
            })?;
        let directory = env::var_os("MIB_WIKI_MODEL_PATH")
            .map(PathBuf::from)
            .unwrap_or_else(|| home.join("models/qwen3-0.6b-4bit"));
        if !executable.is_file()
            || !verify_assets(&directory, include_str!("../../model-assets/qwen3.sha256"))
        {
            return None;
        }
        Some(Self {
            executable,
            directory,
            wiki: true,
            process: None,
        })
    }

    pub fn generate(&mut self, prompt: &str, task: &str) -> io::Result<String> {
        self.request(json!({"prompt":prompt,"task":task}))?
            .get("generated")
            .and_then(Value::as_str)
            .map(ToOwned::to_owned)
            .ok_or_else(|| io::Error::other("local wiki model did not return a result"))
    }

    pub fn close(&mut self) {
        self.process.take();
    }

    fn connect(&mut self) -> io::Result<&mut ModelProcess> {
        if self.process.is_none() {
            let mut command = Command::new(&self.executable);
            command.arg(&self.directory);
            if self.wiki {
                command.arg("wiki");
            }
            let mut child = command
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .stderr(Stdio::null())
                .spawn()?;
            let input = child
                .stdin
                .take()
                .expect("the process configured a stdin pipe");
            let output = child
                .stdout
                .take()
                .expect("the process configured a stdout pipe");
            self.process = Some(ModelProcess {
                child,
                input,
                output,
            });
        }
        Ok(self.process.as_mut().expect("the process is connected"))
    }

    fn request(&mut self, request: Value) -> io::Result<Value> {
        let response = {
            let process = self.connect()?;
            send_frame(&mut process.input, &request).and_then(|()| read_frame(&mut process.output))
        };
        let response = match response {
            Ok(Some(value)) => value,
            Ok(None) | Err(_) => {
                self.process.take();
                return Err(io::Error::other("local model process disconnected"));
            }
        };
        Ok(response)
    }

    fn embed(&mut self, request: Value) -> io::Result<[f32; DIMENSIONS]> {
        let response = self.request(request)?;
        let raw = response
            .get("vector")
            .and_then(Value::as_array)
            .filter(|values| values.len() == DIMENSIONS)
            .ok_or_else(|| io::Error::other("local model did not return an embedding"))?;
        let mut vector = [0.0; DIMENSIONS];
        for (offset, value) in raw.iter().enumerate() {
            vector[offset] = value
                .as_f64()
                .map(|number| number as f32)
                .filter(|number| number.is_finite())
                .ok_or_else(|| io::Error::other("local model returned a non-finite embedding"))?;
        }
        Ok(vector)
    }

    pub fn query(&mut self, text: &str) -> io::Result<[f32; DIMENSIONS]> {
        self.embed(json!({"text": format!("task: search result | query: {text}")}))
    }

    fn text_document(&mut self, title: &str, body: &str) -> io::Result<[f32; DIMENSIONS]> {
        self.embed(json!({"text": format!("title: {title} | text: {body}")}))
    }

    fn document(&mut self, work: &Pending) -> io::Result<[f32; DIMENSIONS]> {
        match work {
            Pending::Text { title, body, .. } => self.text_document(title, body),
            Pending::Image { encoded, .. } => self.embed(json!({"jpeg": encoded})),
        }
    }
}

// Search requests and indexing share one local model process. The database lock
// is released while the model works.
pub struct Index {
    model: Mutex<Model>,
    pending: Condvar,
    screening: Mutex<Option<ScreeningSubjects>>,
}

impl Index {
    pub fn new(model: Model) -> Self {
        Self {
            model: Mutex::new(model),
            pending: Condvar::new(),
            screening: Mutex::new(None),
        }
    }

    pub fn sensitive_wiki_source(&self, title: &str, body: &str) -> io::Result<bool> {
        let mut subjects = self
            .screening
            .lock()
            .map_err(|_| io::Error::other("classifier lock poisoned"))?;
        let mut model = self
            .model
            .lock()
            .map_err(|_| io::Error::other("model lock poisoned"))?;
        if subjects.is_none() {
            *subjects = Some(ScreeningSubjects::embed(|title, body| {
                model.text_document(title, body)
            })?);
        }
        let sample = model.text_document(title, body)?;
        Ok(subjects
            .as_ref()
            .expect("screening subjects are initialized")
            .sensitive(&sample))
    }

    pub fn wake(&self) {
        self.pending.notify_one();
    }

    pub fn search_vector(&self, query: &str) -> io::Result<[f32; DIMENSIONS]> {
        self.model
            .lock()
            .map_err(|_| io::Error::other("model lock poisoned"))?
            .query(query)
    }

    pub fn start<S: Send + 'static>(
        self: &Arc<Self>,
        state: Arc<Mutex<S>>,
        memory: fn(&mut S) -> Option<&mut MemoryStore>,
    ) {
        let index = self.clone();
        thread::spawn(move || {
            if let Err(error) = index.drain(&state, memory) {
                eprintln!("Memex indexing stopped: {}", error.kind());
            }
        });
    }

    fn drain<S>(
        &self,
        state: &Mutex<S>,
        memory: fn(&mut S) -> Option<&mut MemoryStore>,
    ) -> io::Result<()> {
        loop {
            let mut state_guard = state
                .lock()
                .map_err(|_| io::Error::other("core lock poisoned"))?;
            let work = loop {
                let Some(store) = memory(&mut state_guard) else {
                    return Ok(());
                };
                if let Some(work) = store.next_pending().map_err(io::Error::other)? {
                    break work;
                }
                state_guard = self
                    .pending
                    .wait(state_guard)
                    .map_err(|_| io::Error::other("core lock poisoned"))?;
            };
            drop(state_guard);

            let result = self
                .model
                .lock()
                .map_err(|_| io::Error::other("model lock poisoned"))?
                .document(&work);
            let mut state_guard = state
                .lock()
                .map_err(|_| io::Error::other("core lock poisoned"))?;
            let Some(store) = memory(&mut state_guard) else {
                return Ok(());
            };
            store
                .complete_embedding(&work, result.ok().as_ref())
                .map_err(io::Error::other)?;
        }
    }
}
