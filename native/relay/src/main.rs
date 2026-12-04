mod install;
mod lifecycle;

// Chrome starts this host per profile. Keep stdout reserved for native messaging bytes.
use fs2::FileExt;
use serde_json::Value;
use std::env;
use std::fs::{DirBuilder, OpenOptions};
use std::io::{self, Read, Write};
use std::net::Shutdown;
use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt};
use std::os::unix::net::UnixStream;
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{self, Command, ExitCode, Stdio};
use std::sync::mpsc;
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

const CONNECT_TIMEOUT: Duration = Duration::from_secs(10);
const CONNECT_INTERVAL: Duration = Duration::from_millis(200);
const BUFFER_BYTES: usize = 65_536;

#[derive(Clone)]
struct Log(PathBuf);

impl Log {
    fn new(home: &Path) -> Self {
        let folder = home.join("logs");
        let _ = DirBuilder::new()
            .recursive(true)
            .mode(0o700)
            .create(&folder);
        Self(folder.join("relay.log"))
    }

    fn event(&self, event: &str) {
        if let Ok(mut file) = OpenOptions::new()
            .append(true)
            .create(true)
            .mode(0o600)
            .open(&self.0)
        {
            let now = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap_or_default();
            let line = format!("{} pid={} {event}\n", now.as_secs(), process::id());
            let _ = file.write_all(line.as_bytes());
        }
    }
}

fn home() -> Option<PathBuf> {
    if let Some(path) = env::var_os("MIB_HOME").filter(|value| !value.is_empty()) {
        return Some(path.into());
    }
    env::var_os("HOME")
        .map(PathBuf::from)
        .map(|base| base.join("Library/Application Support/MemexInBrowser"))
}

fn launch_args(home: &Path) -> Option<Vec<String>> {
    let raw = std::fs::read(home.join("relay.json")).ok()?;
    let mut document: Value = serde_json::from_slice(&raw).ok()?;
    serde_json::from_value(document["launch"].take()).ok()
}

fn connect(home: &Path, log: &Log) -> Option<UnixStream> {
    let path = home.join("core.sock");
    if let Ok(stream) = UnixStream::connect(&path) {
        return Some(stream);
    }
    let startup = OpenOptions::new()
        .create(true)
        .write(true)
        .truncate(false)
        .mode(0o600)
        .open(home.join("relay-start.lock"))
        .ok()?;
    let deadline = Instant::now() + CONNECT_TIMEOUT;
    loop {
        if let Ok(stream) = UnixStream::connect(&path) {
            return Some(stream);
        }
        match FileExt::try_lock_exclusive(&startup) {
            Ok(()) => break,
            Err(error)
                if error.kind() == io::ErrorKind::WouldBlock && Instant::now() < deadline =>
            {
                thread::sleep(CONNECT_INTERVAL);
            }
            Err(_) => return None,
        }
    }
    if let Ok(stream) = UnixStream::connect(&path) {
        return Some(stream);
    }
    let launch = launch_args(home)?;
    let (executable, argv) = launch.split_first()?;
    let result = Command::new(executable)
        .args(argv)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .process_group(0)
        .spawn();
    log.event(if result.is_ok() {
        "launched_core"
    } else {
        "launch_failed"
    });

    let deadline = Instant::now() + CONNECT_TIMEOUT;
    while Instant::now() < deadline {
        thread::sleep(CONNECT_INTERVAL);
        if let Ok(stream) = UnixStream::connect(&path) {
            return Some(stream);
        }
    }
    None
}

fn forward(mut input: impl Read, mut output: impl Write) -> io::Result<()> {
    let mut buffer = [0u8; BUFFER_BYTES];
    loop {
        match input.read(&mut buffer) {
            Ok(0) => return Ok(()),
            Ok(count) => {
                output.write_all(&buffer[..count])?;
                output.flush()?;
            }
            Err(error) if error.kind() == io::ErrorKind::Interrupted => {}
            Err(error) => return Err(error),
        }
    }
}

fn relay(stream: UnixStream, log: &Log) -> io::Result<()> {
    let to_core = stream.try_clone()?;
    let from_core = stream.try_clone()?;
    let (done, wait) = mpsc::channel();
    let writer_done = done.clone();
    let writer_log = log.clone();
    thread::spawn(move || {
        let result = forward(io::stdin().lock(), to_core);
        writer_log.event(if result.is_ok() {
            "stdin_eof"
        } else {
            "socket_write_error"
        });
        let _ = writer_done.send(());
    });
    let reader_log = log.clone();
    thread::spawn(move || {
        let result = forward(from_core, io::stdout().lock());
        reader_log.event(if result.is_ok() {
            "socket_eof"
        } else {
            "stdout_or_socket_error"
        });
        let _ = done.send(());
    });
    let _ = wait.recv();
    let _ = stream.shutdown(Shutdown::Both);
    Ok(())
}

fn report_unavailable() {
    let payload = br#"{"type":"core_unavailable"}"#;
    let mut stdout = io::stdout().lock();
    let _ = stdout.write_all(&(payload.len() as u32).to_le_bytes());
    let _ = stdout.write_all(payload);
    let _ = stdout.flush();
}

fn main() -> ExitCode {
    if let Some(command) = env::args().nth(1).filter(|command| {
        matches!(
            command.as_str(),
            "install-host" | "uninstall-host" | "install-app" | "uninstall-app"
        )
    }) {
        return match install::run(&command) {
            Ok(()) => ExitCode::SUCCESS,
            Err(error) => {
                eprintln!("Memex host setup: {error}");
                ExitCode::FAILURE
            }
        };
    }
    if let Some(home) = home() {
        let log = Log::new(&home);
        log.event("start");
        if let Some(stream) = connect(&home, &log) {
            log.event("connected");
            if relay(stream, &log).is_ok() {
                log.event("exit=0");
                return ExitCode::SUCCESS;
            }
        }
        log.event("core_unavailable exit=1");
    }
    report_unavailable();
    ExitCode::FAILURE
}
