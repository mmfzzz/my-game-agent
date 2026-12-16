"""Exercise a local-only Compose instance. Never uses model credentials."""
import os
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright


def check(page, base):
    assert page.request.get(base + "/api/me").json()["mode"] == "local", "请使用本地规则模式测试"
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base + "/register")
    page.fill("[name=email]", f"v22-{uuid4().hex[:8]}@example.org")
    page.fill("[name=password]", str(uuid4()))
    page.click("form button")
    page.get_by_text("经营咖啡店", exact=True).click()
    page.click("#generate")
    page.wait_for_selector("#publish:enabled, #retry")
    assert page.locator("#publish:enabled").count(), page.locator("#viewer").inner_text()
    expect(page.locator(".jobs .done")).to_have_count(5)
    expect(page.locator(".mission")).to_contain_text("3 阶段")
    page.screenshot(path="tmp/plan.jpg",full_page=True)
    report = page.locator("#qaReport")
    expect(report).to_contain_text("主动策略")
    expect(report.locator("tbody tr")).to_have_count(3)
    expect(report.locator("li.miss")).to_have_count(0)
    report.screenshot(path="tmp/quality.jpg")
    page.set_viewport_size({"width":390,"height":844})
    assert report.evaluate("el => el.scrollWidth <= el.clientWidth && el.getBoundingClientRect().right <= innerWidth")
    page.set_viewport_size({"width":1440,"height":960})
    frame = page.frame_locator("iframe")
    frame.locator("section button").click()
    buttons = frame.locator("#actions button")
    expect(buttons.nth(1)).to_be_disabled()
    frame.locator("#pause").click()
    frame.get_by_text("继续游戏").click()
    page.keyboard.press("1")
    expect(buttons.nth(1)).to_be_enabled()
    frame.locator("main").screenshot(path="tmp/workshop.jpg")
    for turn in range(6):
        if buttons.nth(1).is_disabled():
            buttons.nth(0).click()
        buttons.nth(1).click()
        if "拿铁" in frame.locator("#order").inner_text():
            buttons.nth(2).click()
        frame.locator("button.order").click()
        if turn == 1:
            buttons.nth(5).click()
            expect(frame.locator("#cash")).to_contain_text("Lv.2")
    expect(frame.locator("h1")).to_have_text("营业目标达成")
    frame.get_by_text("重新开始").click()
    expect(frame.locator("#progress")).to_have_text("0 / 6 单")
    page.fill("textarea", "改成 75 秒")
    page.click("#generate")
    page.wait_for_selector("#status small:text('V2 ')")
    page.wait_for_selector("#publish:enabled, #retry")
    assert page.locator("#publish:enabled").count(), page.locator("#viewer").inner_text()
    expect(page.locator(".mission")).to_contain_text("复用逻辑")
    expect(page.locator(".mission")).to_contain_text("75 秒")
    expect(report).to_contain_text("75")
    page.click("#publish")
    page.wait_for_url(base+"/")
    page.get_by_text("模拟经营", exact=True).filter(visible=True).first.click()
    page.locator(".card").first.click()
    frame.get_by_text("开始游戏").click()
    expect(frame.locator("#clock")).to_contain_text("75 秒")
    assert not errors, errors
    print("PASS V2.2 quality report, mobile, plan, production, orders, upgrade, win, restart, reuse, publish, play", page.url)


if __name__ == "__main__":
    Path("tmp").mkdir(exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width":1440,"height":960})
        page.set_default_timeout(25000)
        check(page, os.getenv("TEST_ORIGIN", "http://127.0.0.1:4373"))
        browser.close()
