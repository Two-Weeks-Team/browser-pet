"""Save a synthetic Chrome page and open the result after the core restarts."""

import json
import os
from io import BytesIO

from PIL import Image, ImageDraw
from playwright.sync_api import expect
from sqlcipher3 import dbapi2

from conftest import connected, start_core, wait
from memex_in_browser.cli import request

KEY = b"e" * 32
URL = "https://memex-fixture.test/reading/lease/"
INPUTS = "".join(f'<input value="SYNTHETICFORMSECRET{i}">' for i in range(10))
GALLERY = "".join(f'<img src="assets/photo-{i}.jpg" alt="사진 {i}" width="100" height="76">' for i in range(20))
PAGE = f"""<!doctype html>
<meta charset="utf-8">
<title>임대차를 읽는 합성 페이지</title>
<main><h1>임대차 갱신</h1><p>기존 임대차 계약을 연장하는 절차를 설명합니다.
<a href="https://memex-fixture.test/next" onclick="event.preventDefault()">절차 확인</a></p>
<form>{INPUTS}</form>
<div contenteditable>SYNTHETICEDITABLESECRET</div>
<div style="width:500px">{GALLERY}</div>
<img src="assets/icon.jpg" width="24" height="24" alt="아이콘">
<img src="assets/ad.jpg" width="100" height="76" alt="광고"></main>"""


def image_route(route):
    name = route.request.url.rsplit("/", 1)[1]
    size = (24, 24) if name == "icon.jpg" else (300, 250) if name == "ad.jpg" else (200, 152)
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((8, 8, size[0] - 8, size[1] - 8), fill="darkred")
    draw.text((12, 12), name, fill="white")
    png = BytesIO()
    image.save(png, "JPEG")
    route.fulfill(content_type="image/jpeg", body=png.getvalue())


def restart_memory_core(env):
    env.core.terminate()
    env.core.wait(5)
    env.core = start_core(env.h, env.core_log, memory_key=KEY)
    assert wait(lambda: connected(env) == set(env.profile_ids.values()), 25)


def test_saved_page_can_be_found_and_opened_after_core_restart(env):
    restart_memory_core(env)
    ctx = env.contexts["A"]
    route = lambda request: request.fulfill(content_type="text/html; charset=utf-8", body=PAGE)
    ctx.route(URL, route)
    ctx.route(f"{URL}assets/*", image_route)
    page = ctx.new_page()
    panel = ctx.new_page()
    try:
        page.goto(URL)
        panel.goto(f"chrome-extension://{env.ext_id}/sidepanel/sidepanel.html")
        expect(panel.locator("#status")).to_contain_text("코어에 연결")
        page.bring_to_front()
        start = page.evaluate("performance.now()")
        link = page.get_by_role("link", name="절차 확인")
        for _ in range(20):
            link.click()
        page.wait_for_timeout(1800)
        elapsed = page.evaluate("performance.now()") - start
        panel.locator("#save-page").evaluate("(button) => button.click()", timeout=3000)
        expect(panel.locator("#save-page-result")).to_have_text("이 페이지를 저장했어요.")
        with dbapi2.connect(str(env.h / "memory.sqlite3")) as db:
            db.execute(f"""PRAGMA key = "x'{KEY.hex()}'" """)
            raw, body = db.execute("SELECT reading, body FROM page_visits JOIN pages ON pages.id=page_id").fetchone()
            reading = json.loads(raw)
            images = db.execute("SELECT url, thumbnail FROM page_images ORDER BY id").fetchall()
        db.close()
        assert len(images) == 20 and all("/photo-" in url for url, _ in images)
        assert all(thumbnail.startswith(b"\xff\xd8") and len(thumbnail) <= 18_000 for _, thumbnail in images)
        for file in env.h.glob("memory.sqlite3*"):
            assert all(thumbnail not in file.read_bytes() for _, thumbnail in images)

        assert "SYNTHETICFORMSECRET" not in body and "SYNTHETICEDITABLESECRET" not in body
        paragraphs = [region for region in reading["regions"] if region["type"] == "p"]
        [paragraph] = paragraphs
        assert abs(paragraph["ms"] - elapsed) <= 0.20 * elapsed
        assert len(reading["clicks"]) == 20
        for click in reading["clicks"]:
            assert (click["type"], click["url"], click["region"]) == (
                "a", "https://memex-fixture.test/next", paragraph["id"],
            )
        use_meaning = bool(os.environ.get("MIB_EMBEDDING_MODEL_PATH"))
        if use_meaning:
            assert wait(
                lambda: request(env.h, {"type": "status"}, "status")["embedding_pending"] == 0, 30,
            )
        restart_memory_core(env)

        query = panel.locator("#memory-query")
        query.fill("SYNTHETICEDITABLESECRET")
        query.press("Enter")
        expect(panel.locator("#memory-search-result")).to_have_text("검색 결과가 없어요.")
        query.fill("임대차")
        query.press("Enter")
        source = panel.get_by_role("link", name="임대차를 읽는 합성 페이지")
        expect(source).to_have_attribute("href", URL)
        if use_meaning:
            panel.locator("#memory-mode").select_option("meaning")
            query.fill("세입자가 지금 살고 있는 집에서 더 지낼 방법은?")
            query.press("Enter")
            expect(source).to_have_attribute("href", URL, timeout=20000)
        with ctx.expect_page() as opened:
            source.click()
        original = opened.value
        try:
            original.wait_for_url(URL)
            expect(original.get_by_role("heading", name="임대차 갱신")).to_be_visible()
        finally:
            original.close()

        if use_meaning:
            panel.locator("#memory-mode").select_option("image")
            query.fill("붉은 사진")
            query.press("Enter")
            thumbnails = panel.locator("#memory-results img")
            expect(thumbnails).to_have_count(5, timeout=20000)
            assert all(item.startswith("data:image/jpeg;base64,") for item in thumbnails.evaluate_all(
                "(items) => items.map((image) => image.src)",
            ))
            panel.locator("#memory-mode").select_option("meaning")
            query.fill("임대차")
            query.press("Enter")
            expect(panel.get_by_role("button", name="기억 삭제")).to_have_count(1, timeout=10000)

        panel.once("dialog", lambda dialog: dialog.accept())
        panel.get_by_role("button", name="기억 삭제").click()
        expect(panel.locator("#memory-search-result")).to_have_text("기억을 삭제했어요.")
        restart_memory_core(env)
        query.press("Enter")
        expect(panel.locator("#memory-search-result")).to_have_text("검색 결과가 없어요.", timeout=20000)
        panel.locator("#memory-mode").select_option("keyword")
        query.fill("임대차")
        query.press("Enter")
        expect(panel.locator("#memory-search-result")).to_have_text("검색 결과가 없어요.")
    finally:
        panel.close()
        page.close()
        ctx.unroute(URL, route)
        ctx.unroute(f"{URL}assets/*", image_route)
