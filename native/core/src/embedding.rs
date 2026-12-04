use crate::store::{DIMENSIONS, MemoryStore, Pending};
use crate::wire::{read_frame, send_frame};
use serde_json::{Value, json};
use std::env;
use std::io;
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::sync::{Arc, Condvar, Mutex};
use std::thread;

pub const SWIFT_MODEL_REVISION: &str = "embeddinggemma-2-8bit-7505ef2-swift-3.33.0-image70";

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
            .unwrap_or_else(|| home.join("models/embeddinggemma-2-8bit"));
        if !executable.is_file() || !directory.join("model.safetensors").is_file() {
            return None;
        }
        Some(Self {
            executable,
            directory,
            process: None,
        })
    }

    fn connect(&mut self) -> io::Result<&mut ModelProcess> {
        if self.process.is_none() {
            let mut child = Command::new(&self.executable)
                .arg(&self.directory)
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

    fn request(&mut self, request: Value) -> io::Result<[f32; DIMENSIONS]> {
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
        self.request(json!({"text": format!("task: search result | query: {text}")}))
    }

    fn document(&mut self, work: &Pending) -> io::Result<[f32; DIMENSIONS]> {
        match work {
            Pending::Text { title, body, .. } => {
                self.request(json!({"text": format!("title: {title} | text: {body}")}))
            }
            Pending::Image { encoded, .. } => self.request(json!({"jpeg": encoded})),
        }
    }
}

// Search requests and indexing share one local model process. The database lock
// is released while the model works.
pub struct Index {
    model: Mutex<Model>,
    pending: Condvar,
}

impl Index {
    pub fn new(model: Model) -> Self {
        Self {
            model: Mutex::new(model),
            pending: Condvar::new(),
        }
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
