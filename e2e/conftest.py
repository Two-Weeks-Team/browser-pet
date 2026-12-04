"""End-to-end setup: one core, five Chromium profiles with the unpacked extension, a local test page.

Nothing here touches a real Chrome profile: every profile is a fresh user-data-dir under /tmp.
"""

from __future__ import annotations

import contextlib
import json
import os
import shlex
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import BrowserContext, Page, sync_playwright

from memex_in_browser.cli import CoreUnavailable, request
from memex_in_browser.extid import extension_id
from memex_in_browser.install_host import BROWSER_DIRS, HOST_NAME, install_host, uninstall_host
from memex_in_browser.paths import db_path, socket_path, soul_path

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "extension"
ARTIFACTS = Path(os.environ.get("MIB_E2E_ARTIFACTS", ROOT / "e2e" / "artifacts"))
FIXTURE_PAGE = (ROOT / "e2e" / "fixtures" / "page.html").read_bytes()
# A, B and C are the three profiles of criterion ①. D holds the typing tests, which fill its hourly cap
# first, so their speech never uses up a bubble another test needs. Within a profile every test makes
# the log state it checks (see fill_hourly_cap), so the tests pass in any order. E holds the tests whose
# candidate must be spoken (a bubble): nothing else speaks there, and they use fewer bubbles than its cap.
PROFILES = ("A", "B", "C", "D", "E")
# Where to install the native messaging manifest: "user-data" (default: only
# <user-data-dir>/NativeMessagingHosts), "browser" (only the per-browser folders in ~/Library) or "both".
# Measured on macOS 27.2 with Playwright's Chrome for Testing: with --user-data-dir the browser reads only
# <user-data-dir>/NativeMessagingHosts; "browser" alone does not connect. See docs/M1_ACCEPTANCE.md.
NM_MODE = os.environ.get("MIB_E2E_NM", "user-data")
HEADLESS = os.environ.get("MIB_E2E_HEADED") != "1"
SPEECH_KEY = b"m" * 32


def wait(pred, timeout: float, interval: float = 0.1):
    deadline = time.monotonic() + timeout
    while True:
        value = pred()
        if value:
            return value
        if time.monotonic() >= deadline:
            return value
        time.sleep(interval)


class _PageHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - http.server API
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(FIXTURE_PAGE)))
        self.end_headers()
        self.wfile.write(FIXTURE_PAGE)

    def log_message(self, *args):
        pass


@dataclass
class Env:
    h: Path
    ext_id: str
    base_url: str
    contexts: dict[str, BrowserContext] = field(default_factory=dict)
    profile_ids: dict[str, str] = field(default_factory=dict)
    user_data: dict[str, Path] = field(default_factory=dict)
    core: subprocess.Popen | None = None
    core_log: Path | None = None
    nm_paths: list[Path] = field(default_factory=list)

    def page_url(self, name) -> str:
        return f"{self.base_url}/p/{name}"

    def open(self, profile: str, name: str) -> Page:
        page = self.contexts[profile].new_page()
        page.goto(self.page_url(name))
        # The content script reports the tab to the core; give it a moment to arrive.
        wait(lambda: page.evaluate("document.readyState") == "complete", 5)
        time.sleep(0.8)
        return page


def spawn_core(h: Path, log: Path, *, memory_key: bytes | None = None) -> subprocess.Popen:
    env = dict(os.environ, MIB_HOME=str(h))
    if memory_key is None and env.get("MIB_E2E_NATIVE_SPEECH") == "1":
        memory_key = SPEECH_KEY
    if native := os.environ.get("MIB_E2E_NATIVE_CORE"):
        args = [str(Path(native).resolve(strict=True)), "run"]
    else:
        args = [sys.executable, "-m", "memex_in_browser.cli", "run"]
    if memory_key is not None:
        args.append("--memory-key-stdin")
    with open(log, "ab") as out:
        process = subprocess.Popen(
            args, env=env, stdout=out, stderr=out,
            stdin=subprocess.PIPE if memory_key is not None else subprocess.DEVNULL,
        )
    if memory_key is not None:
        try:
            with process.stdin:
                process.stdin.write(memory_key)
        except BaseException:
            _stop_process(process)
            raise
    return process


def wait_core_ready(h: Path) -> None:
    def up():
        try:
            return request(h, {"type": "status"}, "status", timeout=1)
        except (CoreUnavailable, OSError):
            return None

    assert wait(up, 10), "core did not start"


def start_core(h: Path, log: Path, *, memory_key: bytes | None = None) -> subprocess.Popen:
    """Start a core and wait until it answers; a core that never answers is stopped, not left behind."""
    p = spawn_core(h, log, memory_key=memory_key)
    try:
        wait_core_ready(h)
    except BaseException:
        _stop_process(p)
        raise
    return p


def status(env: Env) -> dict:
    return request(env.h, {"type": "status"}, "status")


def connected(env: Env) -> set[str]:
    try:
        return {p["profile_id"] for p in status(env)["profiles"] if p["connected"]}
    except (CoreUnavailable, OSError):
        return set()


def inject(env: Env, *, rule: str, profile: str, page: str, evidence_ids, facts) -> dict:
    cand = {"rule": rule, "profile_id": env.profile_ids[profile], "page_url": page,
            "evidence_ids": list(evidence_ids), "facts": facts}
    return request(env.h, {"type": "inject", "candidate": cand}, "decision")


def revisit_facts(title="테스트 페이지", profile_name="업무"):
    return {"last_visit_at": datetime.now(timezone.utc).isoformat(), "profile_name": profile_name,
            "dwell_seconds": 720, "title": title}


def db(env: Env) -> sqlite3.Connection:
    # Read-only look at the speech log for assertions; the core stays the only writer.
    if os.environ.get("MIB_E2E_NATIVE_SPEECH") == "1":
        from sqlcipher3 import dbapi2
        connection = dbapi2.connect(f"file:{env.h / 'memory.sqlite3'}?mode=ro", uri=True)
        connection.execute(f"""PRAGMA key = "x'{SPEECH_KEY.hex()}'" """)
        return connection
    return sqlite3.connect(f"file:{db_path(env.h)}?mode=ro", uri=True)


def rows(env: Env, sql: str, args=()):
    con = db(env)
    try:
        return con.execute(sql, args).fetchall()
    finally:
        con.close()


def bubbles_this_hour(env: Env, profile: str) -> int:
    since = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    return rows(env, "SELECT count(*) FROM utterance_log WHERE profile_id = ? AND outcome = 'bubble' AND ts >= ?",
                (env.profile_ids[profile], since))[0][0]


def fill_hourly_cap(env: Env, profile: str, tag: str) -> None:
    """Use up the profile's bubbles this hour on pages with no tab, so its next candidate is a dot.
    Typing left over from an earlier test (it counts for 2 s) defers a candidate; wait it out."""
    spoken = 0
    deadline = time.monotonic() + 10
    for i in range(20):
        d = inject(env, rule="revisit", profile=profile, page=env.page_url(f"{tag}-fill-{i}"),
                   evidence_ids=[f"{tag}-fill-{i}"], facts=revisit_facts())
        if d["outcome"] == "dot":
            return
        if d["outcome"] == "defer" and time.monotonic() < deadline:
            time.sleep(0.5)  # the deferred candidate is decided later; it can only fill the cap further
            continue
        spoken += 1
        if spoken > 3:
            break
    raise AssertionError(f"{profile} still speaks after filling its cap: {d}")


@contextlib.contextmanager
def every_candidate_a_dot(env: Env):
    """Set the hourly cap to 0 while the block runs, so a candidate that would be spoken is a dot without
    using up a profile's bubbles; the soul.md that was there comes back afterwards."""
    path = soul_path(env.h)
    before = path.read_text(encoding="utf-8")
    v0 = status(env)["soul_version"]
    try:  # the write and the reload check are inside, so a slow reload still gets soul.md put back
        path.write_text(before.replace("max_per_hour: 3", "max_per_hour: 0"), encoding="utf-8")
        assert wait(lambda: status(env)["soul_version"] != v0, 5, 0.05), "soul.md was not reloaded"
        yield
    finally:
        path.write_text(before, encoding="utf-8")
        assert wait(lambda: status(env)["soul_version"] == v0, 5, 0.05), "soul.md was not restored"


CAT_LABEL = "Memex in Browser 고양이: "
DOT_LABEL = CAT_LABEL + "할 말이 있어요. 누르면 보여요"


def cat_label(page: Page) -> str | None:
    """The cat's accessible name, which carries its state. The cat sits in a closed shadow root, so it is
    read from Chrome's accessibility tree over CDP rather than from the DOM."""
    cdp = page.context.new_cdp_session(page)
    try:
        nodes = cdp.send("Accessibility.getFullAXTree").get("nodes", [])
    finally:
        cdp.detach()
    for n in nodes:
        name = (n.get("name") or {}).get("value") or ""
        if name.startswith(CAT_LABEL):
            return name
    return None


def wait_for_dot(page: Page, timeout: float = 3) -> bool:
    return bool(wait(lambda: cat_label(page) == DOT_LABEL, timeout))


def shown_at(env: Env, utterance_id: int):
    r = rows(env, "SELECT shown_at FROM utterance_log WHERE id = ?", (utterance_id,))
    return r[0][0] if r else None


def _refuse_existing_manifests(browsers) -> None:
    """Browser-folder modes write into ~/Library: never replace a manifest that is already there."""
    found = [Path(os.path.expanduser(BROWSER_DIRS[b])) / f"{HOST_NAME}.json" for b in browsers]
    found = [str(f) for f in found if f.exists()]
    if found:
        pytest.exit(f"MIB_E2E_NM={NM_MODE}: a native messaging manifest already exists and would be replaced: "
                    f"{', '.join(found)}. Remove it first or use the default user-data mode.", returncode=2)


def _stop_process(p: subprocess.Popen) -> None:
    if p.poll() is None:
        p.send_signal(signal.SIGTERM)
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(5)


def _stop_core(e: Env) -> None:
    if e.core:
        _stop_process(e.core)


def _close_quietly(ctx: BrowserContext) -> None:
    try:
        ctx.close()
    except Exception:
        pass


def _keep_logs_and_uninstall(e: Env, browsers, extra) -> None:
    try:
        relay_log = e.h / "logs" / "relay.log"
        if relay_log.exists():
            shutil.copy(relay_log, ARTIFACTS / "relay.log")
        (ARTIFACTS / "nm_paths.json").write_text(
            json.dumps({"mode": NM_MODE, "paths": [str(p) for p in e.nm_paths]}, indent=2))
    finally:
        # The test manifests must go even when keeping the logs failed (a full disk, say).
        uninstall_host(h=e.h, browsers=browsers, extra_dirs=extra)


@pytest.fixture(scope="module")
def env():
    # Every resource registers its cleanup as soon as it exists, so a failure while setting up
    # (installing the host, starting Playwright, launching a profile) still stops and removes it.
    with contextlib.ExitStack() as cleanup:
        ARTIFACTS.mkdir(parents=True, exist_ok=True)
        for stale in ("relay.log", "nm_paths.json"):
            (ARTIFACTS / stale).unlink(missing_ok=True)
        h = Path(tempfile.mkdtemp(prefix="mib-e2e-", dir="/tmp"))
        cleanup.callback(shutil.rmtree, h, ignore_errors=True)
        ext_id = extension_id(json.loads((EXT / "manifest.json").read_text())["key"])
        server = ThreadingHTTPServer(("127.0.0.1", 0), _PageHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cleanup.callback(server.shutdown)
        e = Env(h=h, ext_id=ext_id, base_url=f"http://127.0.0.1:{server.server_address[1]}")
        e.core_log = ARTIFACTS / "core.log"
        e.core_log.write_bytes(b"")
        # The cleanup is registered before waiting, so a core that never gets ready is stopped too.
        e.core = spawn_core(h, e.core_log)
        cleanup.callback(_stop_core, e)
        wait_core_ready(h)

        for name in PROFILES:
            e.user_data[name] = h / f"profile-{name}"
            e.user_data[name].mkdir()
        browsers = ("chromium", "chrome-for-testing") if NM_MODE in ("both", "browser") else ()
        extra = [e.user_data[n] / "NativeMessagingHosts" for n in PROFILES] if NM_MODE in ("both", "user-data") else []
        _refuse_existing_manifests(browsers)
        if native_app := os.environ.get("MIB_E2E_NATIVE_APP"):
            app = Path(native_app).resolve(strict=True)
            native_relay = app / "Contents/MacOS/mib-relay"
            flags = [arg for directory in extra for arg in ("--manifest-dir", str(directory))]
            assert flags and not browsers, "this fixture installs into the isolated Chrome directories"
            cleanup.callback(
                subprocess.run, [native_relay, "uninstall-host", "--home", str(h)], check=True
            )
            result = subprocess.run(
                [native_relay, "install-host", "--home", str(h), "--app", str(app), *flags],
                capture_output=True, check=True, text=True,
            )
            e.nm_paths = [Path(line) for line in result.stdout.splitlines()]
            # This fixture controls restarts and supplies its own test key. The separate
            # app-launch acceptance uses the installed launch config as written.
            config_path = h / "relay.json"
            config = json.loads(config_path.read_text())
            config["launch"] = []
            config_path.write_text(json.dumps(config) + "\n")
        else:
            cleanup.callback(_keep_logs_and_uninstall, e, browsers, extra)
            e.nm_paths = install_host(extension_id=ext_id, h=h, python=Path(sys.executable), browsers=browsers,
                                      extra_dirs=extra, launch=())
            if relay := os.environ.get("MIB_E2E_NATIVE_RELAY"):
                relay = Path(relay).resolve(strict=True)
                wrapper = h / "bin" / "mib-relay"
                wrapper.write_text(
                    f'#!/bin/sh\nexport MIB_HOME={shlex.quote(str(h))}\nexec {shlex.quote(str(relay))} "$@"\n'
                )

        pw = sync_playwright().start()
        cleanup.callback(pw.stop)
        for name in PROFILES:
            ctx = pw.chromium.launch_persistent_context(
                str(e.user_data[name]),
                channel="chromium",
                headless=HEADLESS,
                args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"],
            )
            cleanup.callback(_close_quietly, ctx)
            e.contexts[name] = ctx
            sw = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker", timeout=15000)
            assert sw.evaluate("chrome.runtime.id") == ext_id, "extension id is not fixed by the manifest key"
            pid = wait(lambda: sw.evaluate("chrome.storage.local.get('profile_id').then(r => r.profile_id || null)"), 10)
            assert pid
            e.profile_ids[name] = pid
        yield e
