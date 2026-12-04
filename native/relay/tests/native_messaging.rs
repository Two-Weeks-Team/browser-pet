use serde_json::{Value, json};
use std::fs;
use std::io::{Read, Write};
use std::os::unix::net::UnixListener;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicU32, Ordering};
use std::thread;
use std::time::{Duration, Instant};

struct Home(PathBuf);

impl Home {
    fn new() -> Self {
        static NEXT: AtomicU32 = AtomicU32::new(0);
        let name = format!(
            "/tmp/mib-relay-test-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed),
        );
        let home = Self(PathBuf::from(name));
        fs::create_dir(&home.0).unwrap();
        home
    }
}

impl Drop for Home {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn launch_relay(home: &Path) -> Command {
    let mut command = Command::new(env!("CARGO_BIN_EXE_mib-relay"));
    command
        .env("MIB_HOME", home)
        .arg("chrome-extension://test/");
    command
}

fn frame(body: &[u8]) -> Vec<u8> {
    let mut data = (body.len() as u32).to_le_bytes().to_vec();
    data.extend(body);
    data
}

fn round_trip(home: &Home, socket: UnixListener) {
    let from_chrome = frame(r#"{"type":"hello","profile_name":"합성 프로필"}"#.as_bytes());
    let from_core = frame(r#"{"type":"welcome","soul_name":"보리"}"#.as_bytes());
    let sent = from_chrome.clone();
    let reply = from_core.clone();
    let server = thread::spawn(move || {
        socket.set_nonblocking(true).unwrap();
        let deadline = Instant::now() + Duration::from_secs(4);
        let mut stream = loop {
            match socket.accept() {
                Ok((stream, _)) => break stream,
                Err(err) if err.kind() == std::io::ErrorKind::WouldBlock => {
                    assert!(Instant::now() < deadline, "relay never connected");
                    thread::sleep(Duration::from_millis(20));
                }
                Err(err) => panic!("{err}"),
            }
        };
        // Darwin inherits the listener's nonblocking mode on accepted sockets.
        stream.set_nonblocking(false).unwrap();
        stream
            .set_read_timeout(Some(Duration::from_secs(3)))
            .unwrap();
        let mut received = vec![0; sent.len()];
        stream.read_exact(&mut received).unwrap();
        assert_eq!(received, sent);
        stream.write_all(&reply).unwrap();
    });
    let mut relay = launch_relay(&home.0)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    let mut stdin = relay.stdin.take().unwrap();
    stdin.write_all(&from_chrome).unwrap();
    stdin.flush().unwrap();
    let mut received = Vec::new();
    relay
        .stdout
        .take()
        .unwrap()
        .read_to_end(&mut received)
        .unwrap();
    assert_eq!(relay.wait().unwrap().code(), Some(0));
    server.join().unwrap();
    assert_eq!(received, from_core);
}

#[test]
fn forwards_framed_bytes_in_both_directions() {
    let home = Home::new();
    let socket = UnixListener::bind(home.0.join("core.sock")).unwrap();
    round_trip(&home, socket);
}

#[test]
fn reports_an_unavailable_core_as_a_native_frame() {
    let home = Home::new();
    let result = launch_relay(&home.0).output().unwrap();
    assert_eq!(result.status.code(), Some(1));
    let length = u32::from_le_bytes(result.stdout[..4].try_into().unwrap()) as usize;
    let payload = &result.stdout[4..];
    assert_eq!(length, payload.len());
    assert_eq!(
        serde_json::from_slice::<Value>(payload).unwrap(),
        json!({"type": "core_unavailable"})
    );
}

#[test]
fn launches_configured_app_when_socket_is_missing() {
    let home = Home::new();
    let marker = home.0.join("app-started");
    let marker_arg = marker.to_str().unwrap();
    fs::write(
        home.0.join("relay.json"),
        serde_json::to_vec(&json!({"launch": ["/usr/bin/touch", marker_arg]})).unwrap(),
    )
    .unwrap();
    let mut relay = launch_relay(&home.0)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();

    let deadline = Instant::now() + Duration::from_secs(4);
    while !marker.exists() {
        if Instant::now() > deadline {
            let _ = relay.kill();
            panic!("configured app launch did not run");
        }
        thread::sleep(Duration::from_millis(20));
    }
    let server = UnixListener::bind(home.0.join("core.sock")).unwrap();
    server.set_nonblocking(true).unwrap();
    loop {
        match server.accept() {
            Ok((mut stream, _)) => {
                stream.write_all(&frame(b"{\"type\":\"welcome\"}")).unwrap();
                break;
            }
            Err(err)
                if err.kind() == std::io::ErrorKind::WouldBlock && Instant::now() < deadline =>
            {
                thread::sleep(Duration::from_millis(20));
            }
            Err(err) => {
                let _ = relay.kill();
                panic!("relay did not connect after launch: {err}");
            }
        }
    }
    let output = relay.wait_with_output().unwrap();
    assert!(output.status.success());
    assert_eq!(output.stdout, frame(b"{\"type\":\"welcome\"}"));
}
