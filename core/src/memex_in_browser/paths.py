"""Locations inside the Memex in Browser data folder."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

# sockaddr_un.sun_path is 104 bytes on macOS, including the terminating NUL.
MAX_SOCKET_PATH_BYTES = 103


class PathTooLong(ValueError):
    """The Unix socket path does not fit in sockaddr_un."""


def _ensure_private_dir(p: Path) -> Path:
    p.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(p, 0o700)
    return p


def home() -> Path:
    """Data folder: $MIB_HOME, else ~/Library/Application Support/MemexInBrowser (mode 0700)."""
    env = os.environ.get("MIB_HOME")
    p = Path(env).expanduser() if env else Path.home() / "Library" / "Application Support" / "MemexInBrowser"
    return _ensure_private_dir(p)


def socket_path(h: Path) -> Path:
    p = Path(h) / "core.sock"
    if len(str(p).encode("utf-8")) > MAX_SOCKET_PATH_BYTES:
        raise PathTooLong(f"socket path is longer than {MAX_SOCKET_PATH_BYTES} bytes: {p}")
    return p


def lock_path(h: Path) -> Path:
    return Path(h) / "core.lock"


def db_path(h: Path) -> Path:
    return Path(h) / "memex-in-browser.sqlite3"


def memory_db_path(h: Path) -> Path:
    return Path(h) / "memory.sqlite3"


def soul_path(h: Path) -> Path:
    return Path(h) / "soul.md"


def last_good_soul_path(h: Path) -> Path:
    """Copy of the last soul.md that parsed; used at start-up when soul.md is broken (mode 0600)."""
    return Path(h) / "soul.last-good.md"


def logs_dir(h: Path) -> Path:
    return _ensure_private_dir(Path(h) / "logs")


def device_id(h: Path) -> str:
    """A random per-device identifier, created once and kept in <h>/device_id."""
    p = Path(h) / "device_id"
    try:
        value = p.read_text(encoding="utf-8").strip()
        if value:
            return value
    except FileNotFoundError:
        pass
    _ensure_private_dir(Path(h))
    value = uuid.uuid4().hex
    tmp = p.with_suffix(".tmp")
    tmp.write_text(value + "\n", encoding="utf-8")
    os.replace(tmp, p)
    return value
