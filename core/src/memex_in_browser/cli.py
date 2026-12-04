"""mib: run the core, or talk to a running one."""

from __future__ import annotations

import argparse
import asyncio
import json
import signal
import socket
import struct
import sys
from pathlib import Path

from .paths import db_path, home, lock_path, logs_dir, socket_path, soul_path
from .protocol import PROTOCOL, decode_body, encode
from .server import AlreadyRunning, serve

EXIT_ALREADY_RUNNING = 3


class CoreUnavailable(RuntimeError):
    pass


def _recv_exact(s: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = s.recv(n - len(buf))
        if not chunk:
            raise CoreUnavailable("core closed the connection")
        buf += chunk
    return buf


def request(h: Path, msg: dict, reply_type: str, timeout: float = 5.0) -> dict:
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        try:
            s.connect(str(socket_path(h)))
        except OSError as e:
            raise CoreUnavailable(f"core is not running ({e.strerror})") from e
        s.sendall(encode({"type": "hello", "client": "cli", "protocol": PROTOCOL}) + encode(msg))
        while True:
            (n,) = struct.unpack("<I", _recv_exact(s, 4))
            reply = decode_body(_recv_exact(s, n))
            if reply.get("type") == "error":
                raise CoreUnavailable(f"core error {reply.get('code')}: {reply.get('message')}")
            if reply.get("type") == reply_type:
                return reply
    finally:
        s.close()


def _run(h: Path, memory_key: bytes | None = None) -> int:
    async def main() -> None:
        task = asyncio.current_task()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, task.cancel)
        await serve(h, memory_key=memory_key)

    try:
        asyncio.run(main())
    except AlreadyRunning:
        print("mib: already running", file=sys.stderr)
        return EXIT_ALREADY_RUNNING
    except asyncio.CancelledError:
        pass
    return 0


def _print_status(st: dict) -> None:
    connected = [p for p in st["profiles"] if p["connected"]]
    print(f"core {st['version']} (protocol {st['protocol']})")
    print(f"soul: {st['soul_name']} [{st['soul_version']}]")
    if st.get("soul_error"):
        print(f"soul error: {st['soul_error']}")
    print(f"profiles connected: {len(connected)} of {len(st['profiles'])}")
    for p in st["profiles"]:
        mark = "*" if p["connected"] else " "
        print(f" {mark} {p['profile_id']}  {p['profile_name']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mib")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_run = sub.add_parser("run", help="run the core in the foreground")
    p_run.add_argument("--memory-key-stdin", action="store_true", help=argparse.SUPPRESS)
    p_status = sub.add_parser("status", help="show the running core's status")
    p_status.add_argument("--json", action="store_true")
    p_inject = sub.add_parser("inject", help="send a speech candidate (testing)")
    p_inject.add_argument("--file", required=True, type=Path)
    sub.add_parser("paths", help="print the data folder paths")
    args = parser.parse_args(argv)

    if args.cmd == "run":
        memory_key = sys.stdin.buffer.read(33) if args.memory_key_stdin else None
        if memory_key is not None and len(memory_key) != 32:
            print("mib: expected a 32-byte memory key", file=sys.stderr)
            return 2
        return _run(home(), memory_key)
    h = home()
    if args.cmd == "paths":
        print(json.dumps({
            "home": str(h), "socket": str(socket_path(h)), "lock": str(lock_path(h)), "db": str(db_path(h)),
            "soul": str(soul_path(h)), "logs": str(logs_dir(h)),
        }, ensure_ascii=False, indent=2))
        return 0
    try:
        if args.cmd == "status":
            st = request(h, {"type": "status"}, "status")
            if args.json:
                print(json.dumps(st, ensure_ascii=False))
            else:
                _print_status(st)
            return 0
        if args.cmd == "inject":
            raw = json.loads(args.file.read_text(encoding="utf-8"))
            candidate = raw.get("candidate", raw) if isinstance(raw, dict) else raw
            d = request(h, {"type": "inject", "candidate": candidate}, "decision")
            print(json.dumps(d, ensure_ascii=False))
            return 0
    except CoreUnavailable as e:
        print(f"mib: {e}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
