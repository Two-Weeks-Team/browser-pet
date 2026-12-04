"""The core: one process that owns soul.md, the arbiter, the speech log and the Unix socket.

It opens no TCP port and makes no outgoing connection.
"""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import json
import os
import sqlite3
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlcipher3 import dbapi2

from . import __version__
from .arbiter import Candidate, Decision, Outcome, decide
from .capture import capture_history, capture_images, capture_page, capture_reading
from .meaning import MeaningIndex, MeaningIndexing, MeaningUnavailable
from .memory import MemoryStore
from .paths import db_path, device_id, last_good_soul_path, lock_path, memory_db_path, socket_path, soul_path
from .protocol import MAX_FROM_EXTENSION, MAX_TO_EXTENSION, PROTOCOL, FrameTooLarge, encode, read_frame
from .rules import Link, normalize_url
from .soul import Soul, SoulError, ensure_soul, load_soul
from .store import LogRow, Store

LOG_LIMIT_MAX = 500
SQLITE_INT_MAX = 2**63 - 1
LOG_IDS_MAX = 50  # rows the side panel may ask for by id, besides the recent ones
LOG_REPLY_BUDGET = MAX_TO_EXTENSION - 64 * 1024  # bytes of rows in one get_log reply
TYPING_GRACE_S = 2.0  # typing counts for this long after the last input report
# A trailing input report (see extension/lib/typing.js) says how long before it the input happened. An
# input this old or older has already lapsed, so its report says nothing about typing now.
MAX_INPUT_AGE_MS = int(TYPING_GRACE_S * 1000)


def _input_age_ms(value: Any) -> int | None:
    """How long before the report the input happened, or None for an input that has already lapsed.
    Anything odd counts as "just now"."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return 0
    return value if value < MAX_INPUT_AGE_MS else None


def _log_ids(value: Any) -> list[int]:
    """The row ids a get_log asks for: positive integers SQLite can hold, each once, at most LOG_IDS_MAX."""
    if not isinstance(value, list):
        return []
    ids = [v for v in value if isinstance(v, int) and not isinstance(v, bool) and 0 < v <= SQLITE_INT_MAX]
    return list(dict.fromkeys(ids))[:LOG_IDS_MAX]


class AlreadyRunning(RuntimeError):
    """Another core holds the lock for this data folder."""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Tab:
    url: str
    key: str
    visible: bool
    last_input: datetime | None = None  # when this tab (or one of its frames) last reported typing


@dataclass(eq=False)
class Conn:
    writer: asyncio.StreamWriter
    client: str | None = None
    profile_id: str | None = None
    profile_name: str = ""
    tabs: dict[Any, Tab] = field(default_factory=dict)

    async def send(self, msg: dict) -> None:
        if self.writer.is_closing():
            return
        try:
            self.writer.write(encode(msg, MAX_TO_EXTENSION))
            await self.writer.drain()
        except (ConnectionError, RuntimeError):
            pass


@dataclass
class Deferred:
    candidate: Candidate
    deadline: datetime


def acquire_lock(h: Path) -> int:
    fd = os.open(lock_path(h), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise AlreadyRunning(str(h)) from None
    return fd


def _candidate(raw: Any) -> Candidate:
    if not isinstance(raw, dict):
        raise ValueError("candidate must be an object")
    ids = raw.get("evidence_ids") or []
    facts = raw.get("facts") or {}
    if not isinstance(ids, list) or not isinstance(facts, dict):
        raise ValueError("evidence_ids must be a list and facts an object")
    rule = raw.get("rule")
    if not isinstance(rule, str) or not rule.strip():
        raise ValueError("rule must be a non-empty rule name")  # every logged row names its rule
    return Candidate(
        rule=rule,
        profile_id=str(raw.get("profile_id", "")),
        page_url=str(raw.get("page_url", "")),
        evidence_ids=tuple(ids),  # kept as received; the arbiter accepts non-empty strings only
        facts=facts,
    )


def _soul_error_text(e: Exception) -> str:
    return str(e) if isinstance(e, SoulError) else f"soul.md: cannot be read ({type(e).__name__}: {e})"


def _links_json(links: tuple[Link, ...]) -> list[dict]:
    return [{"url": l.url, "title": l.title} for l in links]


def _row_json(r: LogRow) -> dict:
    return {
        "id": r.id, "ts": r.ts, "profile_id": r.profile_id, "page_key": r.page_key, "rule": r.rule,
        "evidence_ids": list(r.evidence_ids), "outcome": r.outcome, "reason": r.reason, "text": r.text,
        "shown_at": r.shown_at, "links": _links_json(r.links),
    }


class Core:
    def __init__(self, h: Path, *, defer_max_s: float, clock: Callable[[], datetime],
                 typing_grace_s: float = TYPING_GRACE_S, memory_key: bytes | None = None) -> None:
        self.h = h
        self.clock = clock
        self.defer_max = timedelta(seconds=defer_max_s)
        self.typing_grace = timedelta(seconds=typing_grace_s)
        self.device_id = device_id(h)
        memory_path = memory_db_path(h)
        legacy = db_path(h)
        self.memory: MemoryStore | None = None
        if memory_key is not None:
            try:
                self.memory = MemoryStore(memory_path, memory_key)
                self.store = self.memory.speech_store(legacy)
            except (OSError, RuntimeError, ValueError, dbapi2.DatabaseError, sqlite3.DatabaseError) as error:
                if self.memory is not None:
                    self.memory.close()
                    self.memory = None
                print(f"core: memory store unavailable: {type(error).__name__}", file=sys.stderr)
        if self.memory is None:
            self.store = Store() if memory_path.exists() else Store(legacy)
        model = Path(os.environ.get("MIB_EMBEDDING_MODEL_PATH") or h / "models" / "embeddinggemma-2-8bit")
        self.meaning = MeaningIndex(self.memory, model) if self.memory is not None else None
        self.conns: set[Conn] = set()  # extension connections that said hello
        self.open_conns: set[Conn] = set()  # every open connection, closed on shutdown
        self.deferred: dict[str, list[Deferred]] = {}
        self.soul_file = ensure_soul(h)
        self.soul_error: str | None = None
        self.soul_stat: tuple[int, int] | None = None
        self.soul: Soul = self._initial_soul()

    def _stat(self) -> tuple[int, int] | None:
        try:
            st = os.stat(self.soul_file)
        except OSError:
            return None
        return (st.st_mtime_ns, st.st_size)

    def _initial_soul(self) -> Soul:
        from .soul import default_soul_text, parse_soul, silent_soul

        self.soul_stat = self._stat()
        try:
            soul = load_soul(self.soul_file)
        except Exception as e:  # noqa: BLE001 - a broken soul.md must not stop the core
            self.soul_error = _soul_error_text(e)
        else:
            self._remember(soul)
            return soul
        # soul.md is broken: use the last soul that parsed. With none, the user's settings cannot be
        # known, so every rule is off until the file is fixed (the error is shown in the status).
        try:
            return load_soul(last_good_soul_path(self.h))
        except Exception:  # noqa: BLE001
            return silent_soul(parse_soul(default_soul_text()))

    def _remember(self, soul: Soul) -> None:
        """Keep a private copy of a soul that parsed, so a restart with a broken file keeps its rules."""
        path = last_good_soul_path(self.h)
        tmp = path.with_suffix(".tmp")
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                os.fchmod(f.fileno(), 0o600)
                f.write(soul.source)
            os.replace(tmp, path)
        except OSError as e:
            print(f"core: cannot keep a copy of soul.md: {e}", file=sys.stderr)

    # soul watching
    async def check_soul(self) -> None:
        st = self._stat()
        if st == self.soul_stat:
            return
        self.soul_stat = st
        try:
            soul = load_soul(self.soul_file)
        except Exception as e:  # noqa: BLE001 - keep the previous soul whatever went wrong
            self.soul_error = _soul_error_text(e)
            return
        self.soul_error = None
        self._remember(soul)
        if soul.version != self.soul.version:
            self.soul = soul
            await self.broadcast({"type": "soul", "soul_name": soul.name})

    async def broadcast(self, msg: dict) -> None:
        for c in list(self.conns):
            if c.client == "extension":
                await c.send(msg)

    # profiles
    def _tab_typing(self, t: Tab, now: datetime) -> bool:
        return t.last_input is not None and now - t.last_input < self.typing_grace

    def _profile_typing(self, profile_id: str) -> bool:
        # Typing is a time, not a flag: it lapses by itself, so a tab that stopped reporting cannot hold speech.
        now = self.clock()
        return any(self._tab_typing(t, now) for c in self.conns if c.profile_id == profile_id for t in c.tabs.values())

    def status(self) -> dict:
        live = {c.profile_id: c.profile_name for c in self.conns if c.client == "extension" and c.profile_id}
        profiles = [
            {"profile_id": p.profile_id, "profile_name": live.get(p.profile_id, p.name),
             "connected": p.profile_id in live}
            for p in self.store.profiles()
        ]
        return {
            "type": "status", "profiles": profiles, "soul_name": self.soul.name, "soul_version": self.soul.version,
            "soul_error": self.soul_error, "protocol": PROTOCOL, "version": __version__,
            "memory_available": self.memory is not None,
            "embedding_pending": self.memory.pending_embedding_count() if self.memory is not None else None,
            "embedding_failed": self.memory.failed_embedding_count() if self.memory is not None else None,
        }

    # candidates
    def _log(self, c: Candidate, d: Decision) -> int:
        return self.store.log_decision(
            now=self.clock(), device_id=self.device_id, profile_id=c.profile_id, page_url=c.page_url, rule=c.rule,
            evidence_ids=c.evidence_ids, outcome=d.outcome.value, reason=d.reason, text=d.text, links=d.links,
            memory_page_ids=c.memory_page_ids,
        )

    def _has_memory_sources(self, candidate: Candidate) -> bool:
        return not candidate.memory_page_ids or (
            self.memory is not None and self.memory.contains_pages(candidate.memory_page_ids)
        )

    async def process(self, c: Candidate, *, deadline: datetime | None = None) -> tuple[Decision, int | None]:
        if not self._has_memory_sources(c):
            return Decision(Outcome.DROP, "no_evidence"), None
        now = self.clock()
        if deadline is not None and deadline <= now:
            # A retry after the deadline (a tab closed before the next tick expired it) is stale.
            d = Decision(Outcome.DROP, "stale")
            return d, self._log(c, d)
        d = decide(c, now=now, typing=self._profile_typing(c.profile_id), soul=self.soul, history=self.store)
        if d.outcome is Outcome.DEFER and deadline is not None:
            # Still typing elsewhere in this profile: keep waiting under the original deadline.
            self.deferred.setdefault(c.profile_id, []).append(Deferred(c, deadline))
            return d, None
        uid = self._log(c, d)
        if d.outcome is Outcome.DEFER:
            self.deferred.setdefault(c.profile_id, []).append(Deferred(c, now + self.defer_max))
        elif d.outcome in (Outcome.BUBBLE, Outcome.DOT):
            await self._deliver(c, d, uid)
        return d, uid

    async def _deliver(self, c: Candidate, d: Decision, uid: int) -> None:
        key = normalize_url(c.page_url)
        for conn in list(self.conns):
            if conn.client != "extension" or conn.profile_id != c.profile_id:
                continue
            for tab_id, tab in list(conn.tabs.items()):
                if tab.key != key:
                    continue
                msg = {"type": d.outcome.value if d.outcome is Outcome.DOT else "speak", "tab_id": tab_id,
                       "utterance_id": uid, "text": d.text, "links": _links_json(d.links)}
                if d.outcome is Outcome.BUBBLE:
                    msg["rule"] = c.rule
                await conn.send(msg)

    async def retry_deferred(self, profile_id: str) -> None:
        if self._profile_typing(profile_id):
            return
        waiting = self.deferred.pop(profile_id, [])
        for item in waiting:
            await self.process(item.candidate, deadline=item.deadline)

    async def tick(self) -> None:
        """Periodic: drop deferred candidates past their deadline, decide again where typing has lapsed."""
        self.expire_deferred()
        for profile_id in list(self.deferred):
            if not self._profile_typing(profile_id):
                await self.retry_deferred(profile_id)

    def expire_deferred(self) -> None:
        now = self.clock()
        for profile_id in list(self.deferred):
            keep = []
            for item in self.deferred[profile_id]:
                if not self._has_memory_sources(item.candidate):
                    continue
                if item.deadline <= now:
                    self._log(item.candidate, Decision(Outcome.DROP, "stale"))
                else:
                    keep.append(item)
            if keep:
                self.deferred[profile_id] = keep
            else:
                del self.deferred[profile_id]

    # connections
    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        conn = Conn(writer)
        self.open_conns.add(conn)
        try:
            await self._serve_conn(conn, reader)
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            self.open_conns.discard(conn)
            self.conns.discard(conn)
            if conn.profile_id and conn.tabs:
                conn.tabs.clear()
                await self.retry_deferred(conn.profile_id)
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    async def _error(self, conn: Conn, code: str, message: str) -> None:
        await conn.send({"type": "error", "code": code, "message": message})

    async def _serve_conn(self, conn: Conn, reader: asyncio.StreamReader) -> None:
        while True:
            try:
                msg = await read_frame(reader, MAX_FROM_EXTENSION)
            except (FrameTooLarge, ValueError) as e:
                await self._error(conn, "bad_frame", str(e))
                return
            if msg is None:
                return
            kind = msg.get("type")
            if conn.client is None:
                if kind != "hello":
                    await self._error(conn, "hello_required", "the first message must be hello")
                    return
                if type(msg.get("protocol")) is not int or msg.get("protocol") != PROTOCOL:  # true == 1 in Python
                    await self._error(
                        conn, "protocol_mismatch",
                        f"core speaks protocol {PROTOCOL}, client sent {msg.get('protocol')!r}",
                    )
                    return
                if not await self._hello(conn, msg):
                    return
                continue
            try:
                await self._dispatch(conn, kind, msg)
            except ConnectionError:
                raise
            except Exception as e:  # noqa: BLE001 - one bad message must not cost the connection
                print(f"core: {kind!r} failed: {type(e).__name__}: {e}", file=sys.stderr)
                await self._error(conn, "internal_error", f"could not handle {kind!r}: {type(e).__name__}")

    async def _hello(self, conn: Conn, msg: dict) -> bool:
        client = msg.get("client")
        if client == "cli":
            conn.client = "cli"
            return True
        if client != "extension":
            await self._error(conn, "bad_hello", "client must be extension or cli")
            return False
        profile_id = msg.get("profile_id")
        if not isinstance(profile_id, str) or not profile_id:
            await self._error(conn, "bad_hello", "profile_id is required")
            return False
        conn.client = "extension"
        conn.profile_id = profile_id
        conn.profile_name = str(msg.get("profile_name") or profile_id)
        self.store.upsert_profile(profile_id, conn.profile_name, self.device_id, self.clock())
        self.conns.add(conn)
        await conn.send({"type": "welcome", "device_id": self.device_id, "soul_name": self.soul.name,
                         "protocol": PROTOCOL})
        await conn.send({"type": "cat_state", "tab_id": None, "state": "idle"})
        return True

    async def _memory_reply(self, conn: Conn, kind: str, msg: dict) -> dict:
        request = msg.get("req_id")
        if not isinstance(request, str) or not 0 < len(request) <= 64:
            return {"type": "memory_error", "code": "bad_request"}

        def error(code: str) -> dict:
            return {"type": "memory_error", "req_id": request, "code": code}

        memory = self.memory
        if memory is None:
            return error("memory_unavailable")
        try:
            if kind == "save_page":
                url, title, body = (msg.get(field) for field in ("url", "title", "body"))
                if not all(isinstance(value, str) for value in (url, title, body)):
                    return error("bad_capture")
                page = capture_page(url, title, body)
                if page is None:
                    return error("capture_excluded")
                reading = capture_reading(msg.get("reading"))
                identifier = memory.save_page(
                    page.url, page.title, page.body, conn.profile_id,
                    reading=reading, recorded_at=self.clock(), images=capture_images(msg.get("images")),
                )
                if self.meaning is not None:
                    self.meaning.wake()
                return {"type": "memory_saved", "req_id": request, "page_id": identifier}

            if kind == "import_history":
                entries = msg.get("pages")
                if not isinstance(entries, list) or len(entries) > 25:
                    return error("bad_request")
                pages = []
                for entry in entries:
                    if not isinstance(entry, dict):
                        continue
                    url, title = entry.get("url"), entry.get("title")
                    if isinstance(url, str) and isinstance(title, str) and (page := capture_history(url, title)):
                        pages.append(page)
                added = memory.import_history(pages, conn.profile_id)
                if added and self.meaning is not None:
                    self.meaning.wake()
                return {"type": "memory_imported", "req_id": request, "added": added}

            if kind == "delete_memory":
                identifier, url = msg.get("page_id"), msg.get("url")
                if type(identifier) is not int or not 0 < identifier <= SQLITE_INT_MAX or not isinstance(url, str):
                    return error("bad_request")
                memory.delete_page(identifier, url=url)
                return {"type": "memory_deleted", "req_id": request, "page_id": identifier}

            query = msg.get("query")
            if not isinstance(query, str) or not 0 < len(query.strip()) <= 500:
                return error("bad_query")
            mode = msg.get("mode", "keyword")
            if mode == "keyword":
                hits = memory.search_keywords(query)
            elif mode in ("meaning", "image") and self.meaning is not None:
                hits = await self.meaning.search(query, images=mode == "image")
            else:
                return error("bad_request")
            return {"type": "memory_results", "req_id": request, "results": [asdict(row) for row in hits]}
        except MeaningUnavailable:
            return error("meaning_unavailable")
        except MeaningIndexing:
            return error("meaning_indexing")
        except dbapi2.DatabaseError:
            return error("memory_unavailable")

    async def _mention_reading(self, conn: Conn, tab: Tab) -> None:
        memory = self.memory
        if memory is None or capture_history(tab.url, "") is None:
            return
        previous = memory.previous_reading(tab.key)
        if previous is not None:
            await self.process(Candidate(
                "revisit", conn.profile_id, tab.url, (f"visit:{previous.visit_id}",),
                {
                    "last_visit_at": previous.recorded_at, "profile_name": previous.profile_name,
                    "dwell_seconds": previous.dwell_ms / 1000, "title": previous.title,
                },
                (previous.page_id,),
            ))
            return
        if self.meaning is None:
            return
        related = await self.meaning.related(tab.key, self.clock() - timedelta(days=30))
        if related is not None:
            current_id, hits = related
            await self.process(Candidate(
                "related_pages", conn.profile_id, tab.url, tuple(f"page:{hit.id}" for hit in hits),
                {"pages": [asdict(hit) for hit in hits]}, (current_id, *(hit.id for hit in hits)),
            ))

    async def _dispatch(self, conn: Conn, kind: Any, msg: dict) -> None:
        if conn.client == "cli":
            if kind == "status":
                await conn.send(self.status())
            elif kind == "inject":
                try:
                    c = _candidate(msg.get("candidate"))
                except ValueError as e:
                    await self._error(conn, "bad_candidate", str(e))
                    return
                d, uid = await self.process(c)
                await conn.send({"type": "decision", "outcome": d.outcome.value, "reason": d.reason,
                                 "utterance_id": uid})
            else:
                await self._error(conn, "unknown_type", f"unknown message type {kind!r}")
            return
        # extension
        if kind in ("save_page", "search_memory", "delete_memory", "import_history"):
            await conn.send(await self._memory_reply(conn, kind, msg))
        elif kind == "tab":
            tab_id = msg.get("tab_id")
            url = str(msg.get("url") or "")
            key = normalize_url(url)
            old = conn.tabs.get(tab_id)
            # Keep the last input time while the tab stays on the same page; a new page starts clean.
            last_input = old.last_input if old is not None and old.key in (key, "") else None
            if msg.get("typing") is True:  # older extensions report a flag; treat it as one input now
                last_input = self.clock()
            tab = Tab(url, key, bool(msg.get("visible", True)), last_input)
            conn.tabs[tab_id] = tab
            if tab.visible and (old is None or old.key != key or not old.visible):
                await self._mention_reading(conn, tab)
        elif kind == "input":
            tab_id = msg.get("tab_id")
            tab = conn.tabs.get(tab_id)
            if tab is None:  # a frame can report input before its tab reported the page
                tab = conn.tabs[tab_id] = Tab("", "", True)
            age_ms = _input_age_ms(msg.get("age_ms"))
            if age_ms is not None:  # a report that arrived after the grace ran out is not typing
                seen = self.clock() - timedelta(milliseconds=age_ms)
                if tab.last_input is None or seen > tab.last_input:  # a late report never moves it back
                    tab.last_input = seen
        elif kind == "tab_closed":
            if conn.tabs.pop(msg.get("tab_id"), None) is not None:
                await self.retry_deferred(conn.profile_id)
        elif kind == "shown":
            uid = msg.get("utterance_id")
            if isinstance(uid, int) and not isinstance(uid, bool):
                self.store.mark_shown(uid, self.clock())
        elif kind == "get_log":
            try:
                limit = max(0, min(int(msg.get("limit", 50)), LOG_LIMIT_MAX))
            except (TypeError, ValueError):
                limit = 50
            try:
                # Rows asked for by id (what a pressed dot stands for) come first, marked, besides the recent ones.
                picked = self.store.log_by_ids(conn.profile_id, _log_ids(msg.get("ids")))
                first = {r.id for r in picked}
                recent = [r for r in self.store.recent_log(conn.profile_id, limit) if r.id not in first]
                rows, size, truncated = [], 0, False
                for r in [*picked, *recent]:  # each part newest first
                    row = _row_json(r)
                    if r.id in first:
                        row["picked"] = True
                    row_size = len(json.dumps(row, ensure_ascii=False).encode("utf-8")) + 1
                    if size + row_size > LOG_REPLY_BUDGET:  # a row that does not fit is left out, the rest go
                        truncated = True
                        continue
                    size += row_size
                    rows.append(row)
            except Exception as e:  # a failed read still answers this request, so the panel is not left waiting
                print(f"core: 'get_log' failed: {type(e).__name__}: {e}", file=sys.stderr)
                err = {"type": "error", "code": "internal_error",
                       "message": f"could not read the log: {type(e).__name__}"}
                if "req_id" in msg:
                    err["req_id"] = msg["req_id"]
                await conn.send(err)
                return
            reply = {"type": "log", "rows": rows}
            if truncated:
                reply["truncated"] = True
            if "req_id" in msg:
                reply["req_id"] = msg["req_id"]
            await conn.send(reply)
        elif kind == "set_profile_name":
            name = str(msg.get("name") or "").strip()[:100]
            if name:
                conn.profile_name = name
                self.store.upsert_profile(conn.profile_id, name, self.device_id, self.clock())
        else:
            await self._error(conn, "unknown_type", f"unknown message type {kind!r}")

    def close(self) -> None:
        if self.meaning is not None:
            self.meaning.close()
        if self.memory is not None:
            self.memory.close()
        else:
            self.store.close()


async def _every(interval: float, fn) -> None:
    """Run fn forever; one failure is reported and the loop goes on."""
    while True:
        await asyncio.sleep(interval)
        try:
            await fn()
        except Exception as e:  # noqa: BLE001
            print(f"core: {getattr(fn, '__name__', 'task')} failed: {type(e).__name__}: {e}", file=sys.stderr)


async def serve(
    h: Path,
    *,
    soul_poll_s: float = 1.0,
    defer_max_s: float = 60.0,
    typing_grace_s: float = TYPING_GRACE_S,
    ready: asyncio.Event | None = None,
    clock: Callable[[], datetime] = utc_now,
    memory_key: bytes | None = None,
) -> None:
    h = Path(h)
    h.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(h, 0o700)
    sock = socket_path(h)
    lock_fd = acquire_lock(h)
    core: Core | None = None
    server: asyncio.base_events.Server | None = None
    try:
        with contextlib.suppress(FileNotFoundError):
            sock.unlink()  # stale socket from a core that died; we hold the lock, so it is not live
        core = Core(h, defer_max_s=defer_max_s, clock=clock, typing_grace_s=typing_grace_s,
                    memory_key=memory_key)
        old_umask = os.umask(0o177)
        try:
            server = await asyncio.start_unix_server(core.handle, path=str(sock))
        finally:
            os.umask(old_umask)
        os.chmod(sock, 0o600)
        if ready is not None:
            ready.set()

        tasks = [
            asyncio.create_task(_every(soul_poll_s, core.check_soul)),
            asyncio.create_task(_every(min(0.1, max(0.01, defer_max_s / 5)), core.tick)),
        ]
        if core.meaning is not None:
            tasks.append(asyncio.create_task(core.meaning.run()))
        try:
            async with server:
                # Not serve_forever(): on cancel it waits for every connection to close by itself, so one idle
                # client would hold up shutdown. Wait here instead and close all clients before leaving.
                await server.start_serving()
                try:
                    await asyncio.Event().wait()
                finally:
                    for c in list(core.open_conns):
                        c.writer.close()
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    finally:
        if server is not None:
            server.close()
            with contextlib.suppress(FileNotFoundError):
                sock.unlink()
        if core is not None:
            core.close()
        os.close(lock_fd)
