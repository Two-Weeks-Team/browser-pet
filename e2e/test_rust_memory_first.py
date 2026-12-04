"""Compatibility test for the first complete Chrome path through the native core."""

import os

import pytest
from playwright.sync_api import expect

from conftest import connected, start_core, wait

pytestmark = pytest.mark.skipif(
    not os.environ.get("MIB_E2E_NATIVE_CORE"), reason="set MIB_E2E_NATIVE_CORE to a built mib-core",
)
KEY = b"u" * 32
URL = "https://rust-fixture.test/reading/lease/"
TITLE = "Rust 합성 임대차 문서"
HTML = f"""<!doctype html><meta charset=utf-8><title>{TITLE}</title>
<main><h1>임대차 갱신</h1><p>계약이 끝나기 전에 갱신 절차를 살펴봅니다.</p></main>"""


def restart(env):
    env.core.terminate()
    env.core.wait(5)
    env.core = start_core(env.h, env.core_log, memory_key=KEY)
    assert wait(lambda: connected(env) == set(env.profile_ids.values()), 25)


def test_rust_relay_and_core_save_reopen_search_and_delete(env):
    restart(env)
    writer, reader = env.contexts["A"], env.contexts["B"]

    def fixture(route):
        route.fulfill(content_type="text/html; charset=utf-8", body=HTML)

    for context in (writer, reader):
        context.route(URL, fixture)
    page = writer.new_page()
    write_panel = writer.new_page()
    read_panel = reader.new_page()
    panel_url = f"chrome-extension://{env.ext_id}/sidepanel/sidepanel.html"
    try:
        page.goto(URL)
        write_panel.goto(panel_url)
        expect(write_panel.locator("#status")).to_contain_text("코어에 연결")
        page.bring_to_front()
        write_panel.locator("#save-page").evaluate("(button) => button.click()")
        expect(write_panel.locator("#save-page-result")).to_have_text("이 페이지를 저장했어요.")

        restart(env)
        read_panel.goto(panel_url)
        search = read_panel.locator("#memory-query")
        search.fill("임대차")
        search.press("Enter")
        result = read_panel.get_by_role("link", name=TITLE)
        expect(result).to_have_attribute("href", URL)
        with reader.expect_page() as opened:
            result.click()
        original = opened.value
        try:
            original.wait_for_url(URL)
            expect(original.get_by_role("heading", name="임대차 갱신")).to_be_visible()
        finally:
            original.close()

        read_panel.once("dialog", lambda dialog: dialog.accept())
        read_panel.get_by_role("button", name="기억 삭제").click()
        expect(read_panel.locator("#memory-search-result")).to_have_text("기억을 삭제했어요.")
        restart(env)
        search.press("Enter")
        expect(read_panel.locator("#memory-search-result")).to_have_text("검색 결과가 없어요.")
    finally:
        page.close()
        write_panel.close()
        read_panel.close()
        for context in (writer, reader):
            context.unroute(URL, fixture)
