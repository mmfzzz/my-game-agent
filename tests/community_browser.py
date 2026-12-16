"""Run with python -m tests.community_browser. No real accounts or model requests."""
import socket
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import uvicorn
from playwright.sync_api import expect, sync_playwright

from backend import api, config


def exercise(browser, base):
    errors = []
    page = browser.new_page(viewport={"width": 1360, "height": 940})
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(7000)
    page.goto(base)
    card = page.locator(".tile").filter(has_text="深海拾光")
    card.locator("[data-action=comments]").click()
    page.locator("#composer a").click()
    page.locator('a[href*="/register?home="]').click()
    page.fill("[name=email]", "player@example.org")
    page.fill("[name=password]", "fixture-password")
    page.click("form button")
    expect(page.locator("#discussion")).to_be_visible()
    page.locator(".close").click()
    card.locator("[data-action=like]").click()
    expect(card.locator("[data-action=like]")).to_have_attribute("aria-pressed","true")
    card.locator("[data-action=save]").click()
    expect(page.locator("#savedCount")).to_have_text("1")
    page.reload()
    page.locator("[data-view=saved]").click()
    expect(page.locator(".tile")).to_have_count(1)
    expect(card.locator("[data-action=like]")).to_have_text("1")
    page.locator("[data-view=picks]").click()
    expect(page.locator(".card h3").first).to_have_text("花田快递")
    expect(page.locator(".reason").first).to_contain_text("收集玩法")
    page.locator(".search input").fill("深海")
    expect(page.locator(".tile")).to_have_count(1)
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    card.locator("[data-action=comments]").click()
    comment = "深海寻宝很有趣 <b>继续挑战</b>"
    page.fill("#commentForm textarea",comment)
    page.click("#commentForm button")
    expect(page.locator(".comment p")).to_have_text(comment)
    expect(page.locator(".comment p b")).to_have_count(0)
    expect(page.locator("#commentCount")).to_have_text("1 条评论")
    assert page.locator("#discussion").evaluate("el => el.scrollWidth <= el.clientWidth")
    guest = browser.new_page()
    guest.goto(base)
    tile = guest.locator(".tile").filter(has_text="深海拾光")
    expect(tile.locator("[data-action=save]")).to_have_attribute("aria-pressed","false")
    tile.locator("[data-action=comments]").click()
    expect(guest.locator(".comment p")).to_have_text(comment)
    expect(guest.locator("[data-remove]")).to_have_count(0)
    guest.close()
    page.once("dialog", lambda dialog: dialog.accept())
    page.locator("[data-remove]").click()
    expect(page.locator(".noComments")).to_be_visible()
    page.keyboard.press("Escape")
    page.locator("[data-view=saved]").click()
    card.locator("[data-action=like]").click()
    expect(card.locator("[data-action=like]")).to_have_attribute("aria-pressed","false")
    card.locator("[data-action=save]").click()
    expect(page.locator(".emptyFeed")).to_contain_text("还没有收藏")
    assert not errors, errors
    print("PASS guest login return, reactions, persistence, picks, search, mobile comments, guest privacy, deletion")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root, socket.socket() as sock, patch.multiple(
        config, DATA=Path(root), MODEL_KEY=""
    ):
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(api.app, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.05)
            assert server.started
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="chrome")
                exercise(browser, f"http://127.0.0.1:{sock.getsockname()[1]}")
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=5)
