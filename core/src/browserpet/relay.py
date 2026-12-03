"""Native messaging relay. Chrome starts one per profile; it forwards frames to the core socket.

Only the standard library is imported. The relay never parses or logs message contents:
bytes from Chrome go to the core unchanged and bytes from the core go to Chrome unchanged.
"""

from __future__ import annotations

import json
import os
import socket
import struct
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

CONNECT_TIMEOUT_S = 10.0
CONNECT_INTERVAL_S = 0.2
CHUNK = 65536


def _home() -> Path:
    env = os.environ.get("BROWSERPET_HOME")
    return Path(env) if env else Path.home() / "Library" / "Application Support" / "BrowserPet"


class _Log:
    def __init__(self, h: Path) -> None:
        self.path = h / "logs" / "relay.log"
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        except OSError:
            pass

    def __call__(self, event: str) -> None:
        line = f"{datetime.now(timezone.utc).isoformat()} pid={os.getpid()} {event}\n"
        try:
            fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.write(fd, line.encode())
            finally:
                os.close(fd)
        except OSError:
            pass


def _connect(path: Path) -> socket.socket | None:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.connect(str(path))
        return s
    except OSError:
        s.close()
        return None


def _launch_cmd(h: Path) -> list[str]:
    try:
        launch = json.loads((h / "relay.json").read_text(encoding="utf-8")).get("launch") or []
    except (OSError, ValueError, AttributeError):
        return []
    return [str(a) for a in launch] if isinstance(launch, list) else []


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        n = os.write(fd, view)
        view = view[n:]


def _stdin_to_socket(sock: socket.socket, done: threading.Event, log: _Log) -> None:
    try:
        while chunk := os.read(0, CHUNK):
            sock.sendall(chunk)
        log("stdin_eof")
    except OSError:
        log("socket_write_error")
    finally:
        done.set()


def _socket_to_stdout(sock: socket.socket, done: threading.Event, log: _Log) -> None:
    try:
        while chunk := sock.recv(CHUNK):
            _write_all(1, chunk)
        log("socket_eof")
    except OSError:
        log("stdout_or_socket_error")
    finally:
        done.set()


def main() -> int:
    h = _home()
    log = _Log(h)
    sock_path = h / "core.sock"
    log("start")
    sock = _connect(sock_path)
    if sock is None:
        launch = _launch_cmd(h)
        if launch:
            try:
                subprocess.Popen(launch, start_new_session=True, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
                log("launched_core")
            except OSError:
                log("launch_failed")
        deadline = time.monotonic() + CONNECT_TIMEOUT_S
        while sock is None and launch and time.monotonic() < deadline:
            time.sleep(CONNECT_INTERVAL_S)
            sock = _connect(sock_path)
    if sock is None:
        body = json.dumps({"type": "core_unavailable"}).encode()
        _write_all(1, struct.pack("<I", len(body)) + body)
        log("core_unavailable exit=1")
        return 1
    log("connected")
    done = threading.Event()
    for target in (_stdin_to_socket, _socket_to_stdout):
        threading.Thread(target=target, args=(sock, done, log), daemon=True).start()
    done.wait()
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    sock.close()
    log("exit=0")
    return 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)
