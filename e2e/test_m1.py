"""M1 exit criteria, end to end. Test names carry the criterion number from docs/ROADMAP.md."""

from __future__ import annotations

import json
import signal
import time

from memex_in_browser.paths import socket_path, soul_path
from memex_in_browser.soul import default_soul_text

from conftest import (
    ARTIFACTS,
    DOT_LABEL,
    bubbles_this_hour,
    cat_label,
    connected,
    every_candidate_a_dot,
    fill_hourly_cap,
    inject,
    revisit_facts,
    rows,
    shown_at,
    start_core,
    status,
    wait,
    wait_for_dot,
)

NEW_TEMPLATE = "{when} '{profile_name}'에서 {minutes}분 봤던 페이지예요."
MARKUP = '<img src=x onerror="window.__pwned=1">'


def test_c1_three_profiles_connect(env):
    ids = set(env.profile_ids.values())
    assert len(ids) == len(env.profile_ids) >= 3  # A, B, C for criterion ①, plus D and E for typing
    assert wait(lambda: connected(env) == ids, 20), status(env)
    st = status(env)
    assert {p["profile_id"] for p in st["profiles"]} == ids


def test_c3_no_evidence_no_bubble(env):
    ids = []
    for i in range(20):
        d = inject(env, rule="revisit", profile="A", page=env.page_url(f"noev-{i}"), evidence_ids=[], facts={})
        assert (d["outcome"], d["reason"]) == ("drop", "no_evidence")
        ids.append(d["utterance_id"])
    # Only the 20 rows this test made: other tests may have spoken before it.
    mine = rows(env, f"SELECT outcome, reason, shown_at FROM utterance_log WHERE id IN ({','.join('?' * 20)})", ids)
    assert len(mine) == 20
    assert all((o, r, s) == ("drop", "no_evidence", None) for o, r, s in mine)


def test_c3_evidence_bubble_shown(env):
    page = env.open("A", "c3")
    t0 = time.monotonic()
    d = inject(env, rule="revisit", profile="A", page=env.page_url("c3"), evidence_ids=["visit-c3"],
               facts=revisit_facts())
    assert d["outcome"] == "bubble"
    assert wait(lambda: shown_at(env, d["utterance_id"]), 3), "bubble was not shown within 3 s"
    elapsed = time.monotonic() - t0
    page.screenshot(path=str(ARTIFACTS / "c3.png"))
    (ARTIFACTS / "c3.json").write_text(json.dumps({"utterance_id": d["utterance_id"], "seconds_to_shown": elapsed}))
    page.close()


def test_c4_hourly_cap_dot(env):
    pages = [env.open("B", f"c4-{i}") for i in range(5)]
    left = max(0, 3 - bubbles_this_hour(env, "B"))  # 3 when this test runs first, as in a full run
    decisions = []
    for i in range(5):
        decisions.append(inject(env, rule="revisit", profile="B", page=env.page_url(f"c4-{i}"),
                                evidence_ids=[f"visit-c4-{i}"], facts=revisit_facts()))
    assert [d["outcome"] for d in decisions] == ["bubble"] * left + ["dot"] * (5 - left)
    # A dot is not shown text until the cat is pressed; pressing it opens the same text as a bubble.
    assert wait_for_dot(pages[3])
    pages[3].screenshot(path=str(ARTIFACTS / "c4.png"))
    dot_id = decisions[3]["utterance_id"]
    assert shown_at(env, dot_id) is None
    vp = pages[3].viewport_size
    pages[3].bring_to_front()
    pages[3].mouse.click(vp["width"] - 16 - 32, vp["height"] - 16 - 32)
    assert wait(lambda: shown_at(env, dot_id), 3), "pressing the dot did not open the bubble"
    pages[3].screenshot(path=str(ARTIFACTS / "c4-opened.png"))
    sw = env.contexts["B"].service_workers[0]
    method = wait(lambda: sw.evaluate(
        "chrome.storage.local.get(['panel_open_method','panel_open_error']).then(r => r.panel_open_method ? r : null)"), 5)
    (ARTIFACTS / "panel_open.json").write_text(json.dumps(method, ensure_ascii=False))
    assert method and method["panel_open_method"] in ("sidePanel.open", "action_click")
    for p in pages:
        p.close()


def test_c2_soul_reload_5s(env):
    page = env.open("C", "c2")
    v0 = status(env)["soul_version"]
    text = (default_soul_text()
            .replace("이 페이지는 {when} '{profile_name}' 프로필에서 {minutes}분 읽었어요.", NEW_TEMPLATE)
            .replace("name: 보리", "name: 콩"))
    t0 = time.monotonic()
    soul_path(env.h).write_text(text, encoding="utf-8")
    assert wait(lambda: status(env)["soul_version"] != v0, 5, 0.05), "soul.md was not reloaded within 5 s"
    elapsed = time.monotonic() - t0
    st = status(env)
    assert st["soul_name"] == "콩" and st["soul_error"] is None
    d = inject(env, rule="revisit", profile="C", page=env.page_url("c2"), evidence_ids=["visit-c2"],
               facts=revisit_facts())
    assert d["outcome"] == "bubble"
    text_row = rows(env, "SELECT text FROM utterance_log WHERE id = ?", (d["utterance_id"],))[0][0]
    assert text_row == "오늘 '업무'에서 12분 봤던 페이지예요."
    assert wait(lambda: shown_at(env, d["utterance_id"]), 3)
    page.screenshot(path=str(ARTIFACTS / "c2.png"))
    (ARTIFACTS / "c2.json").write_text(json.dumps({"seconds_to_reload": elapsed}))
    soul_path(env.h).write_text(default_soul_text(), encoding="utf-8")
    assert wait(lambda: status(env)["soul_name"] == "보리", 5, 0.05)
    page.close()


def test_c5_log_rows_have_rule_and_evidence(env):
    """Every row names its rule and outcome; bubbles and dots carry at least one evidence id; dropped rows keep
    the evidence they were given (an empty list included) and the reason they were dropped."""
    # Rows of each kind made here, so the check does not depend on which tests ran before.
    # B: its cap is used up by test_c4 in a full run, and later B tests fill it themselves.
    made = [inject(env, rule="revisit", profile="B", page=env.page_url("c5-noev"), evidence_ids=[], facts={})]
    fill_hourly_cap(env, "B", "c5")  # bubbles until the cap, then a dot
    made.append(inject(env, rule="revisit", profile="B", page=env.page_url("c5-dot"), evidence_ids=["c5-dot"],
                       facts=revisit_facts()))
    assert [d["outcome"] for d in made] == ["drop", "dot"]
    log = rows(env, "SELECT id, rule, outcome, reason, evidence_ids FROM utterance_log ORDER BY id")
    assert {o for _, _, o, _, _ in log} >= {"bubble", "dot", "drop"}
    for row_id, rule, outcome, reason, ev in log:
        ids = json.loads(ev)
        assert isinstance(rule, str) and rule.strip(), row_id
        assert outcome in ("bubble", "dot", "drop", "defer"), row_id
        assert isinstance(ids, list), row_id
        if outcome in ("bubble", "dot"):
            assert ids and all(isinstance(i, str) and i.strip() for i in ids), (row_id, ids)
        else:
            assert isinstance(reason, str) and reason.strip(), row_id
    assert any(i == made[0]["utterance_id"] and json.loads(ev) == [] for i, _, _, _, ev in log)


def test_typing_defers(env):
    # D's bubbles are used up first, so what is decided after typing stops is a dot, in any test order.
    fill_hourly_cap(env, "D", "typing")
    page = env.open("D", "typing")
    page.click("#note")
    page.keyboard.type("hello", delay=50)
    time.sleep(0.5)
    d = inject(env, rule="revisit", profile="D", page=env.page_url("typing"), evidence_ids=["visit-typing"],
               facts=revisit_facts())
    assert (d["outcome"], d["reason"]) == ("defer", "typing")
    for _ in range(4):  # keep typing for a while; nothing may be drawn meanwhile
        page.keyboard.type("x", delay=50)
        time.sleep(0.4)
    assert cat_label(page) != DOT_LABEL
    assert not rows(env, "SELECT id FROM utterance_log WHERE evidence_ids = '[\"visit-typing\"]' "
                         "AND outcome IN ('bubble', 'dot')")
    # Stop typing: after the 2 s idle window the core decides again and the dot is drawn.
    assert wait_for_dot(page, 6), "nothing was drawn after typing stopped"
    assert rows(env, "SELECT reason FROM utterance_log WHERE evidence_ids = '[\"visit-typing\"]' "
                     "AND outcome = 'dot'") == [("hourly_limit",)]
    page.close()


def test_typing_counts_two_seconds_from_the_last_key(env):
    """The last key of a burst counts even when it falls inside the reporter's 500 ms gap."""
    fill_hourly_cap(env, "D", "last-key")
    page = env.open("D", "last-key")
    page.click("#note")
    page.keyboard.type("a")
    time.sleep(0.43)
    page.keyboard.type("b")
    last_key = time.monotonic()
    time.sleep(1.7)
    d = inject(env, rule="revisit", profile="D", page=env.page_url("last-key"), evidence_ids=["last-key"],
               facts=revisit_facts())
    assert time.monotonic() - last_key < 2.0
    assert (d["outcome"], d["reason"]) == ("defer", "typing")
    page.close()


def test_a_late_report_of_the_last_key_does_not_hold_speech_past_two_seconds(env):
    """A busy renderer delays the report of the last key past the 2 s grace; 2.2 s after that key the
    candidate is spoken, not deferred."""
    page = env.open("E", "late-report")
    page.click("#note")
    page.keyboard.type("a")
    time.sleep(0.43)
    page.keyboard.type("b")  # inside the reporter's 500 ms gap: reported when the gap ends
    last_key = time.monotonic()
    # Keep the renderer busy past the grace, so the trailing report goes out 2.1 s late.
    page.evaluate("() => { const end = performance.now() + 2130; while (performance.now() < end) {} }")
    time.sleep(max(0.0, 2.2 - (time.monotonic() - last_key)))
    d = inject(env, rule="revisit", profile="E", page=env.page_url("late-report"), evidence_ids=["late-report"],
               facts=revisit_facts())
    assert (d["outcome"], d["reason"]) == ("bubble", "ok")
    page.close()


def test_an_input_event_made_by_the_page_is_not_typing(env):
    page = env.open("E", "script-input")
    page.evaluate("() => document.querySelector('#note').dispatchEvent(new Event('input', {bubbles: true}))")
    time.sleep(0.2)
    d = inject(env, rule="revisit", profile="E", page=env.page_url("script-input"), evidence_ids=["script-input"],
               facts=revisit_facts())
    assert (d["outcome"], d["reason"]) == ("bubble", "ok")
    page.close()


def test_typing_lapses_when_the_tab_leaves_the_page(env):
    """Typing, then leaving for a page the extension does not run on, must not hold speech in other tabs."""
    fill_hourly_cap(env, "D", "leave")  # not deferred → a dot, whatever ran before
    page = env.open("D", "leave-while-typing")
    page.click("#note")
    page.keyboard.type("abc", delay=30)
    page.goto("about:blank")
    other = env.open("D", "after-leave")
    time.sleep(2.1)
    d = inject(env, rule="revisit", profile="D", page=env.page_url("after-leave"), evidence_ids=["after-leave"],
               facts=revisit_facts())
    assert (d["outcome"], d["reason"]) == ("dot", "hourly_limit")
    other.close()
    page.close()


def test_typing_in_an_iframe_defers(env):
    fill_hourly_cap(env, "D", "iframe")  # the deferred candidate later becomes a dot, not a bubble
    page = env.open("D", "iframe-typing")
    page.evaluate("""() => {
        const f = document.createElement('iframe');
        f.id = 'editor';
        f.srcdoc = '<textarea id="inner"></textarea>';
        document.body.append(f);
    }""")
    inner = page.frame_locator("#editor").locator("#inner")
    inner.wait_for()
    time.sleep(0.8)  # let the frame's content script start
    inner.click()
    page.keyboard.type("synthetic note", delay=30)
    d = inject(env, rule="revisit", profile="D", page=env.page_url("iframe-typing"), evidence_ids=["iframe-typing"],
               facts=revisit_facts())
    assert (d["outcome"], d["reason"]) == ("defer", "typing")
    page.close()


def test_dot_arriving_during_a_bubble_waits_and_opens_later(env):
    fill_hourly_cap(env, "B", "dot-wait")  # every candidate for B is a dot from here on
    page = env.open("B", "dot-wait-1")
    vp = page.viewport_size
    cat = (vp["width"] - 16 - 33, vp["height"] - 16 - 33)
    first = inject(env, rule="revisit", profile="B", page=env.page_url("dot-wait-1"), evidence_ids=["dot-wait-1"],
                   facts=revisit_facts())
    assert first["outcome"] == "dot"
    assert wait_for_dot(page)
    page.bring_to_front()
    page.mouse.click(*cat)  # opens the first dot as a bubble
    assert wait(lambda: shown_at(env, first["utterance_id"]), 3)
    page.mouse.move(10, 10)  # off the cat and the bubble, so the bubble's timer runs
    waiting = []
    for name in ("dot-wait-2", "dot-wait-3"):  # two dots arrive while the bubble is open
        page.evaluate(f"history.pushState({{}}, '', '/p/{name}')")
        time.sleep(1.5)  # the content script reports the new address within a second
        d = inject(env, rule="revisit", profile="B", page=env.page_url(name), evidence_ids=[name],
                   facts=revisit_facts())
        assert d["outcome"] == "dot"
        waiting.append(d["utterance_id"])
    assert wait_for_dot(page, 10), "the dots that waited behind the bubble did not show"  # bubble times out at 8 s
    assert all(shown_at(env, u) is None for u in waiting)
    page.mouse.click(*cat)  # one dot stands for both; opening it shows both
    assert wait(lambda: all(shown_at(env, u) for u in waiting), 3), \
        [(u, shown_at(env, u)) for u in waiting]
    page.close()


def test_a_dot_stays_through_a_new_bubble_until_it_is_pressed(env):
    page = env.open("E", "kept-1")
    vp = page.viewport_size
    cat = (vp["width"] - 16 - 33, vp["height"] - 16 - 33)
    page.bring_to_front()
    waiting = []
    with every_candidate_a_dot(env):
        first = inject(env, rule="revisit", profile="E", page=env.page_url("kept-1"), evidence_ids=["kept-1"],
                       facts=revisit_facts())
        assert first["outcome"] == "dot" and wait_for_dot(page)
        page.mouse.click(*cat)  # the dot opens as a bubble
        assert wait(lambda: shown_at(env, first["utterance_id"]), 3)
        page.mouse.move(10, 10)
        for name in ("kept-2", "kept-3"):  # two dots wait behind the bubble
            page.evaluate(f"history.pushState({{}}, '', '/p/{name}')")
            time.sleep(1.5)
            d = inject(env, rule="revisit", profile="E", page=env.page_url(name), evidence_ids=[name],
                       facts=revisit_facts())
            assert d["outcome"] == "dot"
            waiting.append(d["utterance_id"])
    page.mouse.click(*cat)  # focuses the cat (an open bubble only opens the panel)
    page.keyboard.press("Escape")  # closes the bubble: the two dots come out as one
    assert wait_for_dot(page, 3)
    page.evaluate("history.pushState({}, '', '/p/kept-4')")
    time.sleep(1.5)
    later = inject(env, rule="revisit", profile="E", page=env.page_url("kept-4"), evidence_ids=["kept-4"],
                   facts=revisit_facts())
    assert (later["outcome"], later["reason"]) == ("bubble", "ok")
    assert wait(lambda: shown_at(env, later["utterance_id"]), 3)
    page.mouse.click(*cat)
    page.keyboard.press("Escape")  # the new bubble closes; the dot it covered is back
    assert wait_for_dot(page, 3), "the dot was lost under the new bubble"
    assert all(shown_at(env, u) is None for u in waiting)
    page.mouse.click(*cat)
    assert wait(lambda: all(shown_at(env, u) for u in waiting), 3), [(u, shown_at(env, u)) for u in waiting]
    page.close()


def test_the_panel_opened_from_a_dot_lists_its_rows_first(env):
    fill_hourly_cap(env, "B", "panel")
    page = env.open("B", "panel-1")
    vp = page.viewport_size
    waiting = []
    for name in ("panel-1", "panel-2"):
        if waiting:
            page.evaluate(f"history.pushState({{}}, '', '/p/{name}')")
            time.sleep(1.5)
        d = inject(env, rule="revisit", profile="B", page=env.page_url(name), evidence_ids=[name],
                   facts=revisit_facts())
        assert d["outcome"] == "dot"
        waiting.append(d["utterance_id"])
    assert wait_for_dot(page)
    for i in range(50):  # newer rows push the dot's rows out of the 50 most recent
        inject(env, rule="revisit", profile="B", page=env.page_url(f"panel-noise-{i}"), evidence_ids=[], facts={})
    page.bring_to_front()
    page.mouse.click(vp["width"] - 16 - 33, vp["height"] - 16 - 33)
    assert wait(lambda: all(shown_at(env, u) for u in waiting), 3)
    panel = env.contexts["B"].new_page()
    panel.goto(f"chrome-extension://{env.ext_id}/sidepanel/sidepanel.html")
    evidence = lambda: panel.evaluate(  # noqa: E731
        "() => [...document.querySelectorAll('#log > li')].map(li => li.lastElementChild.textContent)")
    assert wait(lambda: len(evidence()) >= 52, 5), evidence()
    assert evidence()[:2] == ["근거 ID: panel-2", "근거 ID: panel-1"]
    panel.close()
    page.close()


def test_each_window_s_panel_lists_only_the_dot_pressed_in_that_window(env):
    """Two windows of one profile: each side panel shows the dot pressed in its own window."""
    fill_hourly_cap(env, "B", "windows")
    ctx = env.contexts["B"]
    sw = ctx.service_workers[0]

    def window_with(url):
        with ctx.expect_page() as made:
            wid = sw.evaluate("(url) => chrome.windows.create({url}).then(w => w.id)", url)
        page = made.value
        page.wait_for_load_state()
        return wid, page

    windows = {name: window_with(env.page_url(name)) for name in ("window-1", "window-2")}
    assert windows["window-1"][0] != windows["window-2"][0]
    time.sleep(1.0)  # the content scripts report their tabs
    for name, (_, page) in windows.items():
        d = inject(env, rule="revisit", profile="B", page=env.page_url(name), evidence_ids=[name],
                   facts=revisit_facts())
        assert d["outcome"] == "dot" and wait_for_dot(page)
        page.bring_to_front()
        vp = page.viewport_size
        page.mouse.click(vp["width"] - 16 - 33, vp["height"] - 16 - 33)
        assert wait(lambda: shown_at(env, d["utterance_id"]), 3)
    panel_url = f"chrome-extension://{env.ext_id}/sidepanel/sidepanel.html"
    for name, (wid, page) in windows.items():
        with ctx.expect_page() as made:
            sw.evaluate("([windowId, url]) => chrome.tabs.create({windowId, url}).then(() => true)", [wid, panel_url])
        panel = made.value
        picked = lambda: panel.evaluate(  # noqa: E731
            """() => [...document.querySelectorAll('#log > li')]
                     .filter(li => li.firstElementChild.textContent.includes('누른 점'))
                     .map(li => li.lastElementChild.textContent)""")
        assert wait(lambda: picked() == [f"근거 ID: {name}"], 5), (name, picked())
        panel.close()
        page.close()


def test_a_waiting_dot_keeps_focus_on_the_bubble_link(env):
    fill_hourly_cap(env, "B", "focus")
    page = env.open("B", "focus-1")
    vp = page.viewport_size
    first = inject(env, rule="revisit", profile="B", page=env.page_url("focus-1"), evidence_ids=["focus-1"],
                   facts=revisit_facts())
    assert first["outcome"] == "dot" and wait_for_dot(page)
    page.bring_to_front()
    page.mouse.click(vp["width"] - 16 - 33, vp["height"] - 16 - 33)  # opens the dot as a bubble with a link
    assert wait(lambda: shown_at(env, first["utterance_id"]), 3)
    # Focus the bubble's link (it sits in a closed shadow root, so through CDP). Focus holds the timer.
    cdp = page.context.new_cdp_session(page)
    doc = cdp.send("DOM.getDocument", {"depth": -1, "pierce": True})["root"]

    def walk(n):
        yield n
        for key in ("children", "shadowRoots"):
            for child in n.get(key, []):
                yield from walk(child)

    link = next(n for n in walk(doc) if n["nodeName"] == "A" and "focus-1" in str(n.get("attributes")))
    cdp.send("DOM.focus", {"nodeId": link["nodeId"]})
    active = lambda: page.evaluate("document.activeElement && document.activeElement.localName")  # noqa: E731
    assert active() == "memex-in-browser-root"
    page.evaluate("history.pushState({}, '', '/p/focus-2')")
    time.sleep(1.5)
    second = inject(env, rule="revisit", profile="B", page=env.page_url("focus-2"), evidence_ids=["focus-2"],
                    facts=revisit_facts())
    assert second["outcome"] == "dot"
    time.sleep(0.5)
    assert active() == "memex-in-browser-root", "the waiting dot redrew the bubble and its link lost focus"
    cdp.detach()
    page.close()


def test_markup_in_title_not_executed(env):
    page = env.open("C", "markup")
    d = inject(env, rule="revisit", profile="C", page=env.page_url("markup"), evidence_ids=["visit-markup"],
               facts=revisit_facts(title=MARKUP, profile_name="<b>업무</b>"))
    assert d["outcome"] == "bubble"
    assert wait(lambda: shown_at(env, d["utterance_id"]), 3)
    time.sleep(0.5)
    assert page.evaluate("window.__pwned") is None
    # The page cannot reach into the closed shadow root, and no <img> was injected anywhere.
    assert page.evaluate("document.querySelectorAll('img[src=x]').length") == 0
    assert page.evaluate("document.querySelector('memex-in-browser-root') !== null")
    assert page.evaluate("document.querySelector('memex-in-browser-root').shadowRoot") is None
    page.screenshot(path=str(ARTIFACTS / "markup.png"))
    sw = env.contexts["C"].service_workers[0]
    assert sw.evaluate("typeof self.__pwned") == "undefined"
    page.close()


def test_hidden_cat_does_not_acknowledge(env):
    """After "hide the cat on this site", a bubble for that page is logged but never marked as shown."""
    page = env.open("C", "hidden-cat")
    vp = page.viewport_size
    cat_left, cat_top = vp["width"] - 16 - 66, vp["height"] - 16 - 66  # 64 px cat + 1 px border each side
    page.bring_to_front()
    page.mouse.move(cat_left + 33, cat_top + 33)  # hovering the cat reveals its close button
    page.mouse.click(cat_left - 6 + 11, cat_top - 6 + 11)
    sw = env.contexts["C"].service_workers[0]
    try:
        assert wait(lambda: page.evaluate("document.querySelector('memex-in-browser-root') === null"), 3)
        time.sleep(0.5)
        d = inject(env, rule="revisit", profile="C", page=env.page_url("hidden-cat"), evidence_ids=["visit-hidden-cat"],
                   facts=revisit_facts())
        assert d["outcome"] == "bubble"
        time.sleep(1.5)
        assert shown_at(env, d["utterance_id"]) is None
        # A page opened while the site is hidden has no cat either.
        later = env.open("C", "hidden-cat-later")
        assert later.evaluate("document.querySelector('memex-in-browser-root') === null")
        # "다시 보이기" in the side panel removes the site from the list: both open pages get the cat back.
        sw.evaluate("chrome.storage.local.set({hidden_sites: []})")
        for p in (page, later):
            assert wait(lambda: p.evaluate("document.querySelector('memex-in-browser-root') !== null"), 3)
        later.close()
    finally:
        # Every test page shares one origin; un-hide it for the rest of the run.
        sw.evaluate("chrome.storage.local.remove('hidden_sites')")
        page.close()


def test_core_restart_reconnects(env):
    ids = set(env.profile_ids.values())
    assert wait(lambda: connected(env) == ids, 20)
    env.core.send_signal(signal.SIGKILL)  # a crash: the socket file stays behind
    env.core.wait(5)
    assert socket_path(env.h).exists()
    time.sleep(1.0)
    t0 = time.monotonic()
    env.core = start_core(env.h, env.core_log)
    assert wait(lambda: connected(env) == ids, 35), status(env)
    (ARTIFACTS / "restart.json").write_text(json.dumps({"seconds_to_reconnect": time.monotonic() - t0}))
    # Use up B's three bubbles this hour here (pages with no tab), so the same path runs whether this test
    # runs alone or after the others: the candidate below is a dot, pressing the cat opens it.
    fill_hourly_cap(env, "B", "restart")
    # After reconnecting, speech reaches an open tab again: the dot is drawn and opens when pressed.
    page = env.open("B", "after-restart")
    page.bring_to_front()
    time.sleep(1.0)
    d = inject(env, rule="wiki_updated", profile="B", page=env.page_url("after-restart"),
               evidence_ids=["topic-restart"], facts={"topic": "시험 주제", "topic_id": "topic-restart"})
    assert d["outcome"] == "dot", d
    assert wait_for_dot(page), "the dot did not reach the tab after the restart"
    vp = page.viewport_size
    page.mouse.click(vp["width"] - 16 - 33, vp["height"] - 16 - 33)
    assert wait(lambda: shown_at(env, d["utterance_id"]), 3), "speech did not reach the tab after the restart"
    page.close()
