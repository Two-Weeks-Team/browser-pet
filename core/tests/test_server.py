import asyncio
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from memex_in_browser import __version__
from memex_in_browser.paths import db_path, socket_path, soul_path
from memex_in_browser.protocol import MAX_FROM_EXTENSION, encode, read_frame
from memex_in_browser.server import serve
from memex_in_browser.soul import default_soul_text

CORE = [sys.executable, "-m", "memex_in_browser.cli"]
NEW_TEMPLATE = "{when}에 '{profile_name}'에서 {minutes}분 봤어요."


def revisit(page="https://a.example/x", ev="e1", profile="p0"):
    return {
        "rule": "revisit", "profile_id": profile, "page_url": page, "evidence_ids": [ev],
        "facts": {"last_visit_at": datetime.now(timezone.utc).isoformat(), "profile_name": "업무",
                  "dwell_seconds": 720, "title": "<b>t</b>"},
    }


@pytest.fixture
def tmp_home():
    h = Path(tempfile.mkdtemp(prefix="mib-", dir="/tmp"))
    yield h
    shutil.rmtree(h, ignore_errors=True)


@asynccontextmanager
async def started(h, **kw):
    ready = asyncio.Event()
    task = asyncio.create_task(serve(h, ready=ready, **kw))
    done, _ = await asyncio.wait({task, asyncio.create_task(ready.wait())}, timeout=5,
                                 return_when=asyncio.FIRST_COMPLETED)
    if task in done:
        task.result()
    assert ready.is_set()
    try:
        yield h
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


@pytest.fixture
async def core(tmp_home):
    async with started(tmp_home, soul_poll_s=0.1):
        yield tmp_home


@pytest.fixture
async def core_fast(tmp_home):
    async with started(tmp_home, soul_poll_s=0.1, defer_max_s=0.5):
        yield tmp_home


class Client:
    def __init__(self, reader, writer):
        self.r, self.w = reader, writer

    async def send(self, msg):
        self.w.write(encode(msg, MAX_FROM_EXTENSION))  # what the core accepts; tests may send big frames
        await self.w.drain()

    async def recv(self, timeout=5.0):
        return await asyncio.wait_for(read_frame(self.r), timeout)

    async def recv_type(self, type_, timeout=5.0):
        deadline = time.monotonic() + timeout
        while True:
            msg = await self.recv(max(0.01, deadline - time.monotonic()))
            if msg is None:
                raise EOFError
            if msg["type"] == type_:
                return msg

    async def recv_answer(self, timeout=5.0):
        """The next log or error reply, past pushes such as cat_state."""
        deadline = time.monotonic() + timeout
        while True:
            msg = await self.recv(max(0.01, deadline - time.monotonic()))
            if msg is None:
                raise EOFError
            if msg["type"] in ("log", "error"):
                return msg

    async def close(self):
        self.w.close()
        try:
            await self.w.wait_closed()
        except Exception:
            pass


async def connect(h):
    r, w = await asyncio.open_unix_connection(str(socket_path(h)))
    return Client(r, w)


async def ext(h, profile_id, name=None, tabs=()):
    c = await connect(h)
    await c.send({"type": "hello", "client": "extension", "protocol": 1, "profile_id": profile_id,
                  "profile_name": name or profile_id, "ext_version": __version__})
    welcome = await c.recv_type("welcome")
    assert welcome["protocol"] == 1 and len(welcome["device_id"]) == 32
    for tab_id, url in tabs:
        await c.send({"type": "tab", "tab_id": tab_id, "url": url, "typing": False, "visible": True})
    return c


async def cli(h, msg, reply_type):
    c = await connect(h)
    await c.send({"type": "hello", "client": "cli", "protocol": 1})
    await c.send(msg)
    try:
        return await c.recv_type(reply_type)
    finally:
        await c.close()


async def status(h):
    return await cli(h, {"type": "status"}, "status")


async def inject(h, cand):
    return await cli(h, {"type": "inject", "candidate": cand}, "decision")


async def settle():
    await asyncio.sleep(0.05)


async def test_socket_mode_0600(core):
    assert stat.S_IMODE(os.stat(socket_path(core)).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(core).st_mode) == 0o700


async def test_stale_socket_removed(tmp_home):
    socket_path(tmp_home).write_text("")
    async with started(tmp_home):
        assert await status(tmp_home)


async def test_second_serve_in_process_refused(core):
    from memex_in_browser.server import AlreadyRunning

    with pytest.raises(AlreadyRunning):
        await serve(core)
    assert await status(core)  # first core still serves; its socket was not removed


async def test_three_profiles_distinct(core):
    conns = [await ext(core, f"p{i}") for i in range(3)]
    await settle()
    st = await status(core)
    assert {p["profile_id"] for p in st["profiles"] if p["connected"]} == {"p0", "p1", "p2"}
    await conns[1].close()
    await settle()
    st = await status(core)
    assert {p["profile_id"] for p in st["profiles"] if p["connected"]} == {"p0", "p2"}
    assert {p["profile_id"] for p in st["profiles"]} == {"p0", "p1", "p2"}
    for c in conns:
        await c.close()


async def test_status_fields(core):
    st = await status(core)
    assert st["soul_name"] == "보리" and st["soul_error"] is None and st["protocol"] == 1
    assert st["version"] == __version__ and len(st["soul_version"]) == 12


async def test_inject_delivers_speak_to_matching_tab(core):
    a = await ext(core, "p0", tabs=[(7, "https://a.example/x?utm_source=1"), (8, "https://a.example/other")])
    b = await ext(core, "p1", tabs=[(7, "https://a.example/x")])
    await settle()
    d = await inject(core, revisit(page="https://a.example/x"))
    assert d["outcome"] == "bubble" and d["reason"] == "ok" and isinstance(d["utterance_id"], int)
    msg = await a.recv_type("speak")
    assert msg["tab_id"] == 7 and msg["utterance_id"] == d["utterance_id"] and msg["rule"] == "revisit"
    assert msg["text"] == "이 페이지는 오늘 '업무' 프로필에서 12분 읽었어요."
    assert msg["links"] == [{"url": "https://a.example/x", "title": "<b>t</b>"}]
    with pytest.raises(asyncio.TimeoutError):
        await b.recv_type("speak", timeout=0.3)  # other profile gets nothing
    await a.send({"type": "shown", "utterance_id": d["utterance_id"]})
    await settle()
    db = sqlite3.connect(db_path(core))
    assert db.execute("SELECT shown_at FROM utterance_log WHERE id=?", (d["utterance_id"],)).fetchone()[0]
    await a.close()
    await b.close()


async def test_inject_without_tab_still_logged(core):
    d = await inject(core, revisit(page="https://nowhere.example/"))
    assert d["outcome"] == "bubble"
    rows = sqlite3.connect(db_path(core)).execute("SELECT outcome FROM utterance_log").fetchall()
    assert rows == [("bubble",)]


async def test_hourly_cap_sends_dot(core):
    a = await ext(core, "p0", tabs=[(i, f"https://a.example/{i}") for i in range(5)])
    await settle()
    outs = [(await inject(core, revisit(page=f"https://a.example/{i}", ev=f"e{i}")))["outcome"] for i in range(5)]
    assert outs == ["bubble"] * 3 + ["dot"] * 2
    dot = await a.recv_type("dot")
    assert dot["tab_id"] == 3 and dot["text"]
    await a.close()


async def test_soul_reload_within_5s_and_broken_soul_kept(core):
    a = await ext(core, "p0", tabs=[(1, "https://a.example/1"), (2, "https://a.example/2"),
                                    (3, "https://a.example/3")])
    v0 = (await status(core))["soul_version"]
    text = default_soul_text().replace("이 페이지는 {when} '{profile_name}' 프로필에서 {minutes}분 읽었어요.",
                                       NEW_TEMPLATE).replace("name: 보리", "name: 콩")
    soul_path(core).write_text(text, encoding="utf-8")
    t0 = time.monotonic()
    while (await status(core))["soul_version"] == v0:
        assert time.monotonic() - t0 < 5
        await asyncio.sleep(0.05)
    assert (await a.recv_type("soul"))["soul_name"] == "콩"
    await inject(core, revisit(page="https://a.example/1", ev="e1"))
    assert (await a.recv_type("speak"))["text"] == "오늘에 '업무'에서 12분 봤어요."

    v1 = (await status(core))["soul_version"]
    soul_path(core).write_text(text[: text.index("rules:")], encoding="utf-8")  # half-written
    t0 = time.monotonic()
    while (st := await status(core))["soul_error"] is None:
        assert time.monotonic() - t0 < 5
        await asyncio.sleep(0.05)
    assert st["soul_version"] == v1 and st["soul_name"] == "콩"
    await inject(core, revisit(page="https://a.example/2", ev="e2"))
    assert (await a.recv_type("speak"))["text"] == "오늘에 '업무'에서 12분 봤어요."

    soul_path(core).write_text(default_soul_text(), encoding="utf-8")
    t0 = time.monotonic()
    while (st := await status(core))["soul_error"] is not None:
        assert time.monotonic() - t0 < 5
        await asyncio.sleep(0.05)
    assert st["soul_name"] == "보리"
    await a.close()


async def test_typing_defers_then_speaks(core):
    a = await ext(core, "p0", tabs=[(1, "https://a.example/x")])
    await a.send({"type": "tab", "tab_id": 1, "url": "https://a.example/x", "typing": True, "visible": True})
    await settle()
    d = await inject(core, revisit())
    assert (d["outcome"], d["reason"]) == ("defer", "typing")
    with pytest.raises(asyncio.TimeoutError):
        await a.recv_type("speak", timeout=0.3)
    await a.send({"type": "tab", "tab_id": 1, "url": "https://a.example/x", "typing": False, "visible": True})
    msg = await a.recv_type("speak")
    assert msg["tab_id"] == 1
    rows = sqlite3.connect(db_path(core)).execute("SELECT outcome, reason FROM utterance_log ORDER BY id").fetchall()
    assert rows == [("defer", "typing"), ("bubble", "ok")]
    await a.close()


async def test_defer_expires_as_stale(core_fast):
    a = await ext(core_fast, "p0", tabs=[(1, "https://a.example/x")])
    await a.send({"type": "tab", "tab_id": 1, "url": "https://a.example/x", "typing": True, "visible": True})
    await settle()
    assert (await inject(core_fast, revisit()))["outcome"] == "defer"
    await asyncio.sleep(1.0)
    rows = sqlite3.connect(db_path(core_fast)).execute(
        "SELECT outcome, reason, evidence_ids FROM utterance_log ORDER BY id").fetchall()
    assert rows == [("defer", "typing", '["e1"]'), ("drop", "stale", '["e1"]')]
    await a.send({"type": "tab", "tab_id": 1, "url": "https://a.example/x", "typing": False, "visible": True})
    with pytest.raises(asyncio.TimeoutError):
        await a.recv_type("speak", timeout=0.3)
    await a.close()


async def test_protocol_mismatch_rejected(core):
    c = await connect(core)
    await c.send({"type": "hello", "client": "extension", "protocol": 2, "profile_id": "p", "profile_name": "p",
                  "ext_version": "9"})
    err = await c.recv()
    assert err["type"] == "error" and err["code"] == "protocol_mismatch"
    assert await c.recv() is None  # closed


async def test_message_before_hello_rejected(core):
    c = await connect(core)
    await c.send({"type": "status"})
    err = await c.recv()
    assert err["type"] == "error" and err["code"] == "hello_required"
    assert await c.recv() is None


async def test_get_log_and_set_profile_name(core):
    a = await ext(core, "p0", name="이전")
    await inject(core, revisit(page="https://a.example/z"))
    await a.send({"type": "set_profile_name", "name": "업무"})
    await a.send({"type": "get_log", "limit": 10, "req_id": "r1"})
    log = await a.recv_type("log")
    assert log["req_id"] == "r1" and log["rows"][0]["rule"] == "revisit" and log["rows"][0]["evidence_ids"] == ["e1"]
    assert log["rows"][0]["links"] == [{"url": "https://a.example/z", "title": "<b>t</b>"}]
    st = await status(core)
    assert [p["profile_name"] for p in st["profiles"]] == ["업무"]
    await a.close()


async def test_bad_frame_closes_only_that_connection(core):
    r, w = await asyncio.open_unix_connection(str(socket_path(core)))
    body = b"not json"
    w.write(len(body).to_bytes(4, "little") + body)
    await w.drain()
    msg = await asyncio.wait_for(read_frame(r), 5)
    assert msg["type"] == "error" and msg["code"] == "bad_frame"
    assert await status(core)


@pytest.fixture
def running_core(tmp_home):
    env = dict(os.environ, MIB_HOME=str(tmp_home))
    p = subprocess.Popen([*CORE, "run"], env=env, stderr=subprocess.PIPE)
    t0 = time.monotonic()
    while subprocess.run([*CORE, "status", "--json"], env=env, capture_output=True).returncode != 0:
        assert time.monotonic() - t0 < 10 and p.poll() is None
        time.sleep(0.1)
    yield tmp_home, env, p
    p.terminate()
    p.wait(5)


def test_second_run_exits_3(running_core):
    _, env, _ = running_core
    r = subprocess.run([*CORE, "run"], env=env, capture_output=True, text=True, timeout=10)
    assert r.returncode == 3 and "already running" in r.stderr


def test_cli_status_inject_and_paths(running_core, tmp_path):
    h, env, p = running_core
    st = json.loads(subprocess.run([*CORE, "status", "--json"], env=env, capture_output=True, text=True).stdout)
    assert st["soul_name"] == "보리"
    human = subprocess.run([*CORE, "status"], env=env, capture_output=True, text=True).stdout
    assert "보리" in human
    f = tmp_path / "c.json"
    f.write_text(json.dumps(revisit()), encoding="utf-8")
    d = json.loads(subprocess.run([*CORE, "inject", "--file", str(f)], env=env, capture_output=True,
                                  text=True).stdout)
    assert d["outcome"] == "bubble"
    paths = json.loads(subprocess.run([*CORE, "paths"], env=env, capture_output=True, text=True).stdout)
    assert paths["socket"] == str(socket_path(h))
    p.terminate()
    assert p.wait(5) == 0
    assert not socket_path(h).exists()


def test_status_when_not_running(tmp_home):
    env = dict(os.environ, MIB_HOME=str(tmp_home))
    r = subprocess.run([*CORE, "status"], env=env, capture_output=True, text=True)
    assert r.returncode == 1 and "not running" in r.stderr


@pytest.mark.parametrize("ids", [[None], [1], [""], ["e1", None]])
async def test_non_string_evidence_dropped_and_logged_as_received(core, ids):
    cand = dict(revisit(), evidence_ids=ids)
    d = await inject(core, cand)
    assert (d["outcome"], d["reason"]) == ("drop", "no_evidence")
    row = sqlite3.connect(db_path(core)).execute(
        "SELECT evidence_ids FROM utterance_log WHERE id=?", (d["utterance_id"],)).fetchone()
    assert json.loads(row[0]) == ids


async def _wait_status(h, pred, limit=5.0):
    t0 = time.monotonic()
    while not pred(st := await status(h)):
        assert time.monotonic() - t0 < limit, st
        await asyncio.sleep(0.05)
    return st


async def test_yaml_value_error_shown_then_fixed_file_reloads(core):
    good = default_soul_text().replace("name: 보리", "name: 콩")
    soul_path(core).write_text(good, encoding="utf-8")
    await _wait_status(core, lambda s: s["soul_name"] == "콩")
    soul_path(core).write_text(good.replace("name: 콩", "name: 2026-13-01"), encoding="utf-8")
    st = await _wait_status(core, lambda s: s["soul_error"] is not None)
    assert st["soul_name"] == "콩"
    soul_path(core).write_text(good.replace("name: 콩", "name: 밤"), encoding="utf-8")
    st = await _wait_status(core, lambda s: s["soul_name"] == "밤")
    assert st["soul_error"] is None


async def test_soul_watcher_survives_unexpected_errors(core, monkeypatch):
    import memex_in_browser.server as server_mod

    real = server_mod.load_soul
    calls = {"n": 0}

    def flaky(path):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("disk hiccup")
        return real(path)

    monkeypatch.setattr(server_mod, "load_soul", flaky)
    soul_path(core).write_text(default_soul_text().replace("name: 보리", "name: 콩"), encoding="utf-8")
    st = await _wait_status(core, lambda s: s["soul_error"] is not None)
    assert "disk hiccup" in st["soul_error"]
    soul_path(core).write_text(default_soul_text().replace("name: 보리", "name: 밤"), encoding="utf-8")
    st = await _wait_status(core, lambda s: s["soul_name"] == "밤")
    assert st["soul_error"] is None


def test_run_starts_with_broken_soul(tmp_home):
    tmp_home.chmod(0o700)
    soul_path(tmp_home).write_text(default_soul_text().replace("name: 보리", "name: 2026-13-01"), encoding="utf-8")
    env = dict(os.environ, MIB_HOME=str(tmp_home))
    p = subprocess.Popen([*CORE, "run"], env=env, stderr=subprocess.PIPE)
    try:
        t0 = time.monotonic()
        while (r := subprocess.run([*CORE, "status", "--json"], env=env, capture_output=True, text=True)).returncode:
            assert p.poll() is None, p.stderr.read().decode()
            assert time.monotonic() - t0 < 10
            time.sleep(0.1)
        st = json.loads(r.stdout)
        assert st["soul_error"] and st["soul_name"] == "보리"
    finally:
        p.terminate()
        p.wait(5)


FEED = {"rule": "feed_ready", "profile_id": "p0", "page_url": "https://a.example/feed",
        "evidence_ids": ["event-1"], "facts": {"period": "테스트"}}


async def test_restart_with_broken_soul_keeps_last_valid_soul(tmp_home):
    from memex_in_browser.paths import last_good_soul_path

    custom = default_soul_text().replace("name: 보리", "name: 콩").replace(
        "feed_ready:\n    enabled: true", "feed_ready:\n    enabled: false")
    assert custom != default_soul_text().replace("name: 보리", "name: 콩")
    soul_path(tmp_home).write_text(custom, encoding="utf-8")
    async with started(tmp_home):
        d = await inject(tmp_home, FEED)
        assert (d["outcome"], d["reason"]) == ("drop", "rule_disabled")
    copy = last_good_soul_path(tmp_home)
    assert copy.read_text(encoding="utf-8") == custom
    assert stat.S_IMODE(copy.stat().st_mode) == 0o600

    soul_path(tmp_home).write_text("broken\n", encoding="utf-8")
    async with started(tmp_home):
        st = await status(tmp_home)
        assert st["soul_error"] and st["soul_name"] == "콩"
        d = await inject(tmp_home, FEED)
        assert (d["outcome"], d["reason"]) == ("drop", "rule_disabled")
    assert copy.read_text(encoding="utf-8") == custom  # a broken file never replaces the copy


async def test_first_start_with_a_broken_soul_and_no_copy_turns_every_rule_off(tmp_home):
    """With no soul that ever parsed, the user's settings cannot be known: show the error, say nothing."""
    from memex_in_browser.paths import last_good_soul_path

    soul_path(tmp_home).write_text(default_soul_text().replace("name: 보리", "name: 2026-13-01"), encoding="utf-8")
    async with started(tmp_home, soul_poll_s=0.1):
        st = await status(tmp_home)
        assert st["soul_error"]
        for cand in (FEED, revisit()):
            d = await inject(tmp_home, cand)
            assert (d["outcome"], d["reason"]) == ("drop", "rule_disabled"), cand["rule"]
        assert not last_good_soul_path(tmp_home).exists()
        # Fixing the file brings the rules back without a restart.
        soul_path(tmp_home).write_text(default_soul_text(), encoding="utf-8")
        st = await _wait_status(tmp_home, lambda s: s["soul_error"] is None)
        d = await inject(tmp_home, FEED)
        assert (d["outcome"], d["reason"]) == ("bubble", "ok")


async def test_first_start_without_a_soul_writes_and_uses_the_bundled_one(tmp_home):
    assert not soul_path(tmp_home).exists()
    async with started(tmp_home):
        assert soul_path(tmp_home).read_text(encoding="utf-8") == default_soul_text()
        st = await status(tmp_home)
        assert st["soul_error"] is None and st["soul_name"] == "보리"
        d = await inject(tmp_home, FEED)
        assert (d["outcome"], d["reason"]) == ("bubble", "ok")


async def test_reload_updates_last_valid_copy(core):
    from memex_in_browser.paths import last_good_soul_path

    text = default_soul_text().replace("name: 보리", "name: 밤")
    soul_path(core).write_text(text, encoding="utf-8")
    await _wait_status(core, lambda s: s["soul_name"] == "밤")
    assert last_good_soul_path(core).read_text(encoding="utf-8") == text


async def test_raising_hourly_cap_is_rejected_and_cap_stays_3(core):
    soul_path(core).write_text(default_soul_text().replace("max_per_hour: 3", "max_per_hour: 4"), encoding="utf-8")
    st = await _wait_status(core, lambda s: s["soul_error"] is not None)
    assert "0-3" in st["soul_error"]
    outs = [(await inject(core, revisit(page=f"https://a.example/cap{i}", ev=f"cap{i}")))["outcome"] for i in range(5)]
    assert outs == ["bubble"] * 3 + ["dot"] * 2


async def test_failure_while_processing_returns_error_and_keeps_connection(core, monkeypatch):
    import memex_in_browser.server as server_mod

    real = server_mod.Core.process

    async def boom(self, c, **kw):
        if c.page_url.endswith("/boom"):
            raise RuntimeError("unexpected")
        return await real(self, c, **kw)

    monkeypatch.setattr(server_mod.Core, "process", boom)
    c = await connect(core)
    await c.send({"type": "hello", "client": "cli", "protocol": 1})
    await c.send({"type": "inject", "candidate": revisit(page="https://a.example/boom")})
    err = await c.recv_type("error")
    assert err["code"] == "internal_error"
    await c.send({"type": "inject", "candidate": revisit(page="https://a.example/fine")})
    assert (await c.recv_type("decision"))["outcome"] == "bubble"
    await c.close()


async def test_nan_dwell_dropped_not_disconnected(core):
    cand = revisit()
    cand["facts"]["dwell_seconds"] = "NaN"
    d = await inject(core, cand)
    assert (d["outcome"], d["reason"]) == ("drop", "no_evidence")



@pytest.mark.parametrize("hello", [{"type": "hello", "client": "cli", "protocol": 1}, None])
async def test_shutdown_does_not_wait_for_idle_clients(tmp_home, hello):
    ready = asyncio.Event()
    task = asyncio.create_task(serve(tmp_home, ready=ready))
    await asyncio.wait_for(ready.wait(), 5)
    c = await connect(tmp_home)
    if hello:
        await c.send(hello)
    await settle()
    task.cancel()
    done, _ = await asyncio.wait({task}, timeout=3)
    await c.close()
    assert task in done, "core shutdown waited for an idle client"


@pytest.mark.parametrize("protocol", [True, 1.0, "1"])
async def test_protocol_must_be_the_integer_1(core, protocol):
    c = await connect(core)
    await c.send({"type": "hello", "client": "cli", "protocol": protocol})
    err = await c.recv_type("error")
    assert err["code"] == "protocol_mismatch"
    await c.close()

@pytest.mark.parametrize("rule", [None, "", 3])
async def test_candidate_without_rule_name_is_refused_not_logged(core, rule):
    cand = revisit()
    if rule is None:
        del cand["rule"]
    else:
        cand["rule"] = rule
    reply = await cli(core, {"type": "inject", "candidate": cand}, "error")
    assert reply["code"] == "bad_candidate"
    assert sqlite3.connect(db_path(core)).execute("SELECT count(*) FROM utterance_log").fetchone()[0] == 0


@pytest.fixture
async def core_grace(tmp_home):
    async with started(tmp_home, soul_poll_s=0.1, typing_grace_s=0.3):
        yield tmp_home


async def test_input_ping_defers_and_releases_after_grace_without_more_messages(core_grace):
    a = await ext(core_grace, "p0", tabs=[(1, "https://a.example/x")])
    await a.send({"type": "input", "tab_id": 1})
    await settle()
    d = await inject(core_grace, revisit())
    assert (d["outcome"], d["reason"]) == ("defer", "typing")
    # No further message: the typing state lapses after the grace period and the bubble goes out.
    msg = await a.recv_type("speak", timeout=2)
    assert msg["tab_id"] == 1
    await a.close()


async def test_stuck_typing_flag_lapses(core_grace):
    a = await ext(core_grace, "p0", tabs=[(1, "https://a.example/x"), (2, "https://a.example/y")])
    # The last report from tab 1 said typing and nothing ever said it stopped (e.g. it navigated away).
    await a.send({"type": "tab", "tab_id": 1, "url": "https://a.example/x", "typing": True, "visible": True})
    await asyncio.sleep(0.5)
    d = await inject(core_grace, revisit(page="https://a.example/y"))
    assert (d["outcome"], d["reason"]) == ("bubble", "ok")
    await a.close()


async def test_input_from_unknown_tab_counts(core_grace):
    a = await ext(core_grace, "p0")
    await a.send({"type": "input", "tab_id": 9})  # an iframe can report before its tab did
    await settle()
    assert (await inject(core_grace, revisit()))["reason"] == "typing"
    await a.close()



async def test_input_age_counts_the_grace_from_the_real_input(core_grace):
    # A trailing report says the input happened 250 ms before the report; with a 0.3 s grace the
    # profile stops typing about 50 ms after the report, not 300 ms after it.
    a = await ext(core_grace, "p0", tabs=[(1, "https://a.example/x")])
    await a.send({"type": "input", "tab_id": 1, "age_ms": 250})
    await asyncio.sleep(0.15)
    d = await inject(core_grace, revisit())
    assert (d["outcome"], d["reason"]) == ("bubble", "ok")
    await a.close()



async def test_a_late_trailing_report_never_moves_the_last_input_back(tmp_home):
    # Frame B reports a fresh input; frame A's trailing report for an older input arrives after it.
    # The core's clock is the test's, so a slow machine cannot let the 0.3 s grace run out on its own.
    now = [datetime.now(timezone.utc)]
    async with started(tmp_home, soul_poll_s=0.1, typing_grace_s=0.3, clock=lambda: now[0]):
        a = await ext(tmp_home, "p0", tabs=[(1, "https://a.example/x")])
        await a.send({"type": "input", "tab_id": 1})
        await a.send({"type": "input", "tab_id": 1, "age_ms": 250})
        await a.send({"type": "get_log", "limit": 1, "req_id": "after-inputs"})
        assert (await a.recv_answer())["req_id"] == "after-inputs"  # both reports are in
        now[0] += timedelta(milliseconds=150)  # 150 ms after the fresh input, 400 ms after the old one
        d = await inject(tmp_home, revisit())
        assert (d["outcome"], d["reason"]) == ("defer", "typing")
        await a.close()

@pytest.mark.parametrize("age", [-500, "250", True, float("nan"), 10_000])
async def test_input_age_out_of_range_never_ends_typing_early(core_grace, age):
    a = await ext(core_grace, "p0", tabs=[(1, "https://a.example/x")])
    msg = {"type": "input", "tab_id": 1, "age_ms": age}
    if age != age:  # NaN cannot be sent as JSON; send the raw token the way a broken client would
        msg["age_ms"] = None
    await a.send(msg)
    await settle()
    d = await inject(core_grace, revisit())
    if isinstance(age, int) and not isinstance(age, bool) and age >= 2000:
        # an input 2 s old or more has already lapsed: the report is ignored
        assert (d["outcome"], d["reason"]) == ("bubble", "ok")
    else:
        assert (d["outcome"], d["reason"]) == ("defer", "typing")
    await a.close()

async def test_an_input_report_older_than_the_grace_is_ignored(core):
    # A trailing report that arrives late (a busy renderer) for an input 2 s old or more says nothing
    # about typing now; it must not be turned into a recent input. The grace here is the real 2 s.
    a = await ext(core, "p0", tabs=[(1, "https://a.example/x")])
    await a.send({"type": "input", "tab_id": 1, "age_ms": 2130})
    await settle()
    d = await inject(core, revisit())
    assert (d["outcome"], d["reason"]) == ("bubble", "ok")
    await a.close()


async def test_an_input_report_inside_the_grace_keeps_its_age(core):
    a = await ext(core, "p0", tabs=[(1, "https://a.example/x")])
    await a.send({"type": "input", "tab_id": 1, "age_ms": 1500})  # 0.5 s of typing left
    await settle()
    d = await inject(core, revisit())
    assert (d["outcome"], d["reason"]) == ("defer", "typing")
    await a.close()


async def test_get_log_puts_the_rows_asked_for_by_id_first_besides_the_recent_ones(core):
    # The rows a dot stands for are older than the recent ones the panel asks for; asked for by id, they
    # come first and marked, besides the recent rows, never twice.
    dots = [await inject(core, revisit(page=f"https://a.example/dot-{i}", ev=f"dot-{i}")) for i in range(2)]
    for i in range(5):
        cand = revisit(page=f"https://a.example/later-{i}", ev=f"later-{i}")
        cand["evidence_ids"] = []
        await inject(core, cand)
    other = await inject(core, revisit(page="https://a.example/other", ev="other", profile="p1"))
    a = await ext(core, "p0")
    picked = [dots[0]["utterance_id"], dots[1]["utterance_id"]]
    await a.send({"type": "get_log", "limit": 3, "ids": [*picked, other["utterance_id"], "7", -1, True],
                  "req_id": "r1"})
    reply = await a.recv_type("log")
    rows = reply["rows"]
    assert [r["id"] for r in rows[:2]] == picked[::-1]  # newest first, like the rest
    assert [r.get("picked") for r in rows] == [True, True, None, None, None]
    assert len({r["id"] for r in rows}) == 5 and other["utterance_id"] not in {r["id"] for r in rows}
    # A recent row that was also asked for is listed once, first.
    await a.send({"type": "get_log", "limit": 3, "ids": [rows[2]["id"]], "req_id": "r2"})
    again = (await a.recv_type("log"))["rows"]
    assert [r["id"] for r in again] == [rows[2]["id"], rows[3]["id"], rows[4]["id"]]
    assert again[0]["picked"] is True
    await a.close()


async def test_get_log_ignores_ids_outside_the_sqlite_integer_range(core):
    row = await inject(core, revisit(page="https://a.example/one", ev="one"))
    a = await ext(core, "p0")
    await a.send({"type": "get_log", "limit": 0, "ids": [row["utterance_id"], 2**63, -(2**63) - 1],
                  "req_id": "r1"})
    reply = await a.recv_answer()
    assert reply["type"] == "log" and reply["req_id"] == "r1"
    assert [(r["id"], r.get("picked")) for r in reply["rows"]] == [(row["utterance_id"], True)]
    await a.close()


async def test_get_log_that_fails_answers_with_its_req_id(core, monkeypatch):
    from memex_in_browser.store import Store

    def boom(*_args, **_kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(Store, "recent_log", boom)
    a = await ext(core, "p0")
    await a.send({"type": "get_log", "limit": 50, "req_id": "r9"})
    reply = await a.recv_answer()
    assert reply["type"] == "error" and reply["req_id"] == "r9" and reply["code"] == "internal_error"
    await a.close()


# --- CodeRabbit review ------------------------------------------------------------------------------


async def test_retry_after_the_deadline_drops_as_stale(tmp_home):
    from datetime import timedelta

    from memex_in_browser.arbiter import Candidate
    from memex_in_browser.server import Core

    now = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
    core = Core(tmp_home, defer_max_s=60, clock=lambda: now)
    c = Candidate(rule="revisit", profile_id="p0", page_url="https://a.example/x", evidence_ids=("e1",),
                  facts=revisit()["facts"])
    d, uid = await core.process(c, deadline=now - timedelta(seconds=1))
    assert (d.outcome, d.reason) == ("drop", "stale") and uid is not None
    rows = core.store.recent_log("p0", 10)
    assert [(r.outcome, r.reason) for r in rows] == [("drop", "stale")]
    # Before the deadline a retry is decided as usual.
    d, _ = await core.process(c, deadline=now + timedelta(seconds=1))
    assert d.outcome == "bubble"


async def test_get_log_stays_under_the_frame_limit_with_long_titles(core):
    long_title = "가" * 30_000
    for i in range(12):
        cand = revisit(page=f"https://a.example/long-{i}", ev=f"long-{i}")
        cand["facts"]["title"] = long_title
        await inject(core, cand)
    a = await ext(core, "p0")
    await a.send({"type": "get_log", "limit": 50, "req_id": "r1"})
    reply = await a.recv_type("log")
    assert reply["req_id"] == "r1" and 1 <= len(reply["rows"]) <= 12
    assert len(json.dumps(reply, ensure_ascii=False).encode()) < 1_000_000
    await a.close()


async def test_get_log_skips_a_row_too_big_for_the_reply_and_keeps_the_rest(core):
    first = await inject(core, revisit(page="https://a.example/first", ev="first"))
    # Evidence IDs are logged as received, so a dropped row can still be huge.
    huge = revisit(page="https://a.example/huge", ev="x" * 1_100_000)
    huge["facts"] = {}
    big = await inject(core, huge)
    assert big["outcome"] == "drop"
    last = await inject(core, revisit(page="https://a.example/last", ev="last"))
    a = await ext(core, "p0")
    await a.send({"type": "get_log", "limit": 50, "req_id": "r1"})
    reply = await a.recv_type("log")
    ids = [r["id"] for r in reply["rows"]]
    assert ids == [last["utterance_id"], first["utterance_id"]]
    assert reply["truncated"] is True
    await a.close()


async def test_get_log_with_a_long_title_returns_every_row(core):
    first = await inject(core, revisit(page="https://a.example/first", ev="first"))
    cand = revisit(page="https://a.example/long", ev="long")
    cand["facts"]["title"] = "가" * 950_000
    long = await inject(core, cand)
    assert long["outcome"] == "bubble"
    a = await ext(core, "p0")
    await a.send({"type": "get_log", "limit": 50})
    reply = await a.recv_type("log")
    assert [r["id"] for r in reply["rows"]] == [long["utterance_id"], first["utterance_id"]]
    assert "truncated" not in reply
    await a.close()


MEMORY_KEY = b"m" * 32


async def test_extension_saves_a_page_and_finds_it_after_core_restart(tmp_home):
    url = "https://fixture.test/reading/lease/"
    async with started(tmp_home, memory_key=MEMORY_KEY) as home:
        client = await ext(home, "capture-profile")
        try:
            await client.send({
                "type": "save_page", "req_id": "save", "url": url,
                "title": "한국어 임대차 합성 문서", "body": "계약 갱신을 확인하는 샘플입니다.",
            })
            reply = await client.recv_type("memory_saved")
            assert reply["req_id"] == "save"
            page_id = reply["page_id"]
        finally:
            await client.close()

    async with started(tmp_home, memory_key=MEMORY_KEY) as home:
        client = await ext(home, "search-profile")
        try:
            await client.send({"type": "search_memory", "req_id": "find", "query": "계약 갱신"})
            reply = await client.recv_type("memory_results")
            assert reply == {
                "type": "memory_results", "req_id": "find",
                "results": [{"id": page_id, "title": "한국어 임대차 합성 문서", "url": url}],
            }
        finally:
            await client.close()


@pytest.mark.parametrize(("url", "body"), [
    ("http://127.0.0.1:8765/private", "private address"),
    ("https://www.youtube.com/results?search_query=hiddenfixture", "search term"),
    ("https://example.test/index#q=hiddenfixture", "search fragment"),
    ("https://example.test/i#/results?q=hiddenfixture", "search route"),
    ("https://example.test/page?access_token=fake-test", "credential in URL"),
    ("https://example.test/page", "-----BEGIN PRIVATE KEY----- fixture"),
    ("https://example.test/page", "AKIA" + "A" * 16),
    ("https://example.test/page", "ghp_" + "a" * 30),
    ("https://example.test/page", "sk-proj-" + "b" * 30),
    ("https://example.test/page", "eyJabcdefghi.eyJ" + "X" * 12 + "." + "Y" * 20),
    *[(f"https://{host}/reading", "private domain") for host in (
        "bankofamerica.com", "chase.com", "wellsfargo.com", "citi.com", "kbfg.com",
        "kbstar.com", "shinhan.com", "wooribank.com", "hanabank.com", "kakaobank.com",
        "tossbank.com", "nhbank.com", "paypal.com", "fidelity.com", "schwab.com",
        "vanguard.com", "mayoclinic.org", "mychart.com", "nhs.uk", "hira.or.kr",
    )],
])
async def test_extension_capture_exclusions_never_echo_candidate(tmp_home, url, body):
    async with started(tmp_home, memory_key=MEMORY_KEY) as home:
        client = await ext(home, "capture-profile")
        try:
            await client.send({
                "type": "save_page", "req_id": "excluded", "url": url,
                "title": "QUARANTINEFIXTURE", "body": body,
            })
            reply = await client.recv_type("memory_error")
            assert reply == {"type": "memory_error", "req_id": "excluded", "code": "capture_excluded"}
            await client.send({"type": "search_memory", "req_id": "find", "query": "QUARANTINEFIXTURE"})
            assert (await client.recv_type("memory_results"))["results"] == []
        finally:
            await client.close()


async def test_memory_requests_without_a_key_report_unavailable(core):
    client = await ext(core, "capture-profile")
    try:
        await client.send({"type": "search_memory", "req_id": "locked", "query": "example"})
        assert await client.recv_type("memory_error") == {
            "type": "memory_error", "req_id": "locked", "code": "memory_unavailable",
        }
    finally:
        await client.close()


def test_cli_rejects_a_short_memory_key_before_creating_a_store(tmp_home):
    result = subprocess.run(
        [*CORE, "run", "--memory-key-stdin"],
        env={**os.environ, "MIB_HOME": str(tmp_home)},
        input=b"x" * 31, capture_output=True, timeout=4,
    )
    assert result.returncode == 2
    assert b"expected a 32-byte memory key" in result.stderr
    assert not (tmp_home / "memory.sqlite3").exists()


async def test_extension_deletes_saved_page_for_all_profiles_and_after_restart(tmp_home):
    async with started(tmp_home, memory_key=MEMORY_KEY) as home:
        a = await ext(home, "capture-profile")
        b = await ext(home, "search-profile")
        try:
            await a.send({
                "type": "save_page", "req_id": "save", "url": "https://fixture.test/retention/",
                "title": "계약갱신", "body": "삭제 후 검색에서 사라지는 문서",
            })
            identifier = (await a.recv_type("memory_saved"))["page_id"]
            await b.send({"type": "delete_memory", "req_id": "delete", "page_id": identifier,
                          "url": "https://fixture.test/retention/"})
            assert await b.recv_type("memory_deleted") == {
                "type": "memory_deleted", "req_id": "delete", "page_id": identifier,
            }
        finally:
            await a.close()
            await b.close()

    async with started(tmp_home, memory_key=MEMORY_KEY) as home:
        client = await ext(home, "capture-profile")
        try:
            await client.send({"type": "search_memory", "req_id": "find", "query": "계약갱신"})
            assert (await client.recv_type("memory_results"))["results"] == []
        finally:
            await client.close()


async def test_history_import_excludes_search_and_preserves_saved_body(tmp_home):
    good = "https://fixture.test/reading/lease/"
    new = "https://fixture.test/reading/other/"
    async with started(tmp_home, memory_key=MEMORY_KEY) as home:
        client = await ext(home, "capture-profile")
        try:
            await client.send({
                "type": "save_page", "req_id": "save", "url": good,
                "title": "Saved title", "body": "SearchableUniqueBody",
            })
            await client.recv_type("memory_saved")
            await client.send({
                "type": "import_history", "req_id": "import",
                "pages": [
                    {"url": good, "title": "Old title"},
                    {"url": new, "title": "ImportedTitle", "body": "InjectedUniqueBody"},
                    {"url": "https://youtube.com/results?search_query=secret", "title": "ExcludedUniqueTitle"},
                ],
            })
            assert await client.recv_type("memory_imported") == {
                "type": "memory_imported", "req_id": "import", "added": 1,
            }
            for query, expected in (
                ("SearchableUniqueBody", [good]), ("ImportedTitle", [new]),
                ("InjectedUniqueBody", []), ("ExcludedUniqueTitle", []),
            ):
                await client.send({"type": "search_memory", "req_id": "find", "query": query})
                answer = await client.recv_type("memory_results")
                assert [row["url"] for row in answer["results"]] == expected
        finally:
            await client.close()


async def test_legacy_speech_log_moves_forward_without_modifying_the_original(tmp_home):
    async with started(tmp_home) as home:
        client = await ext(home, "legacy-profile")
        try:
            await cli(home, {"type": "inject", "candidate": revisit(profile="legacy-profile")}, "decision")
            await client.send({"type": "get_log", "req_id": "before"})
            previous = (await client.recv_type("log"))["rows"]
        finally:
            await client.close()
    legacy = db_path(tmp_home)
    original_bytes = legacy.read_bytes()

    async with started(tmp_home, memory_key=MEMORY_KEY) as home:
        client = await ext(home, "legacy-profile")
        try:
            await client.send({"type": "get_log", "req_id": "after"})
            assert (await client.recv_type("log"))["rows"] == previous
            await cli(home, {
                "type": "inject",
                "candidate": revisit(page="https://encrypted-only.test/p", ev="new-1", profile="legacy-profile"),
            }, "decision")
        finally:
            await client.close()

    assert legacy.read_bytes() == original_bytes
    with sqlite3.connect(legacy) as db:
        assert db.execute("SELECT count(*) FROM utterance_log").fetchone() == (1,)
    assert b"encrypted-only.test" not in (tmp_home / "memory.sqlite3").read_bytes()


async def test_saved_reading_drives_revisit_and_deleting_source_removes_the_speech(tmp_home):
    url = "https://fixture.test/reading/saved/"
    async with started(tmp_home, memory_key=MEMORY_KEY) as home:
        a = await ext(home, "first-profile")
        b = await ext(home, "other-profile")
        try:
            await a.send({
                "type": "save_page", "req_id": "save", "url": url, "title": "지난 읽기",
                "body": "보관한 합성 문서의 읽기 이력입니다.", "reading": {"dwell_ms": 120_000},
            })
            page = (await a.recv_type("memory_saved"))["page_id"]
            await b.send({"type": "tab", "tab_id": 10, "url": url + "?utm_source=fixture", "visible": True})
            speech = await b.recv_type("speak")
            assert speech["rule"] == "revisit"
            assert "first-profile" in speech["text"] and "2분" in speech["text"]
            await b.send({"type": "get_log", "req_id": "before"})
            assert len((await b.recv_type("log"))["rows"]) == 1
            await a.send({"type": "delete_memory", "req_id": "delete", "page_id": page, "url": url})
            await a.recv_type("memory_deleted")
        finally:
            await a.close()
            await b.close()

    async with started(tmp_home, memory_key=MEMORY_KEY) as home:
        client = await ext(home, "other-profile")
        try:
            await client.send({"type": "get_log", "req_id": "after"})
            assert (await client.recv_type("log"))["rows"] == []
        finally:
            await client.close()
