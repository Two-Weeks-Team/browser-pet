import json
import os
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

from memex_in_browser.paths import socket_path

RELAY = [sys.executable, "-m", "memex_in_browser.relay"]


def frame(msg: dict) -> bytes:
    body = json.dumps(msg, ensure_ascii=False).encode()
    return struct.pack("<I", len(body)) + body


def read_frame(stream) -> dict:
    n = struct.unpack("<I", stream.read(4))[0]
    return json.loads(stream.read(n))


@pytest.fixture
def tmp_home():
    h = Path(tempfile.mkdtemp(prefix="mib-", dir="/tmp"))
    yield h
    shutil.rmtree(h, ignore_errors=True)


class FakeCore:
    """Accepts one connection, records every byte, and can send bytes back."""

    def __init__(self, h: Path):
        self.received = bytearray()
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(str(socket_path(h)))
        self.sock.listen(1)
        self.conn = None
        self.connected = threading.Event()
        self.closed = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        self.conn, _ = self.sock.accept()
        self.connected.set()
        try:
            while chunk := self.conn.recv(65536):
                self.received += chunk
        except OSError:
            pass  # closed by the test
        self.closed.set()

    def send(self, data: bytes):
        self.conn.sendall(data)

    def close(self):
        if self.conn:
            self.conn.close()
        self.sock.close()


@pytest.fixture
def fake_core(tmp_home):
    core = FakeCore(tmp_home)
    yield tmp_home, core
    core.close()


def start_relay(h: Path):
    env = dict(os.environ, MIB_HOME=str(h))
    return subprocess.Popen(RELAY + ["chrome-extension://" + "a" * 32 + "/"], env=env, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def test_relay_pipes_frames_unchanged(fake_core):
    h, core = fake_core
    p = start_relay(h)
    up = frame({"type": "hello", "n": 1}) + frame({"type": "tab", "url": "https://a.example/보리"}) + frame({"x": "y" * 70000})
    p.stdin.write(up)
    p.stdin.flush()
    assert core.connected.wait(5)
    down = frame({"type": "welcome"}) + frame({"type": "speak", "text": "안녕"}) + frame({"z": "w" * 70000})
    core.send(down)
    got = p.stdout.read(len(down))
    assert got == down
    deadline = time.monotonic() + 5
    while bytes(core.received) != up:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    p.stdin.close()  # Chrome closed the port
    assert core.closed.wait(5)
    assert p.wait(5) == 0


def test_relay_exits_when_core_goes_away(fake_core):
    h, core = fake_core
    p = start_relay(h)
    p.stdin.write(frame({"type": "hello"}))
    p.stdin.flush()
    assert core.connected.wait(5)
    core.close()
    assert p.wait(5) == 0
    p.stdin.close()


def test_relay_log_has_no_message_bodies(fake_core):
    h, core = fake_core
    p = start_relay(h)
    p.stdin.write(frame({"type": "tab", "url": "https://secret.example/SECRET-123"}))
    p.stdin.flush()
    assert core.connected.wait(5)
    core.send(frame({"type": "speak", "text": "SECRET-123"}))
    p.stdout.read(4)
    p.stdin.close()
    p.wait(5)
    log = (h / "logs" / "relay.log").read_text()
    assert "SECRET-123" not in log and "secret.example" not in log
    assert "connected" in log and "exit" in log


def test_relay_reports_core_unavailable(tmp_home):
    (tmp_home / "relay.json").write_text(json.dumps({"launch": ["false"]}))
    t0 = time.monotonic()
    p = start_relay(tmp_home)
    out, _ = p.communicate(timeout=20)
    assert p.returncode == 1
    n = struct.unpack("<I", out[:4])[0]
    assert json.loads(out[4 : 4 + n]) == {"type": "core_unavailable"} and len(out) == 4 + n
    assert time.monotonic() - t0 < 15


def test_relay_without_relay_json_reports_unavailable(tmp_home):
    p = start_relay(tmp_home)
    out, _ = p.communicate(timeout=20)
    assert p.returncode == 1 and b"core_unavailable" in out


def _core_pid(h: Path):
    r = subprocess.run(["lsof", "-t", str(h / "core.lock")], capture_output=True, text=True)
    return [int(x) for x in r.stdout.split()]


def test_relay_launches_core_when_absent(tmp_home):
    (tmp_home / "relay.json").write_text(json.dumps({"launch": [sys.executable, "-m", "memex_in_browser.cli", "run"]}))
    p = start_relay(tmp_home)
    try:
        p.stdin.write(frame({"type": "hello", "client": "cli", "protocol": 1}) + frame({"type": "status"}))
        p.stdin.flush()
        t0 = time.monotonic()
        st = read_frame(p.stdout)
        assert st["type"] == "status" and st["soul_name"] == "보리"
        assert time.monotonic() - t0 < 10
    finally:
        p.stdin.close()
        p.wait(5)
        for pid in _core_pid(tmp_home):
            os.kill(pid, signal.SIGTERM)
