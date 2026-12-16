"""Run against a disposable offline stack with python -m tests.social_browser."""
import os
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from tests.studio_browser import ready, register


def fits(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.url


def exercise(browser, base):
    page = browser.new_page(viewport={"width": 1360, "height": 980})
    # Keep the host clipboard intact during the sharing test.
    page.add_init_script("""Object.defineProperty(navigator,'clipboard',{value:{
        writeText: async s=>{window.testClip=s},readText: async ()=>window.testClip}})""")
    fan = browser.new_page(viewport={"width": 390, "height": 844})
    assert page.request.get(base+"/api/me").json()["mode"] == "local"
    errors = []
    for p in (page, fan):
        p.on("pageerror", lambda err: errors.append(str(err)))
        p.set_default_timeout(12000)
    page.goto(base)
    card = page.locator(".tile").filter(has=page.locator('a[href="/profile/seed-Mori"]')).first
    card.locator(".detailLink").click()
    expect(page.locator(".detailBody h1")).to_have_text("深海拾光")
    detail = page.url
    page.click("#follow")
    page.click('a[href*="/register?back="]')
    page.fill("[name=email]", f"fan-{uuid4().hex[:8]}@example.org")
    page.fill("[name=password]", str(uuid4()))
    page.click("form button")
    page.wait_for_url(detail)
    page.click("#follow")
    expect(page.locator("#follow")).to_have_text("已关注")
    for key in ("like", "save"):
        button = page.locator("#"+key)
        if button.get_attribute("aria-pressed") == "false":
            button.click()
        expect(button).to_have_attribute("aria-pressed", "true")
    page.fill("#commentForm textarea", "方向键收集珍珠很顺手，期待下一关！")
    page.click("#commentForm button")
    expect(page.locator(".comment").first).to_contain_text("期待下一关")
    page.click("#copyLink")
    expect(page.locator("#notice")).to_contain_text("已复制")
    assert page.evaluate("navigator.clipboard.readText()") == detail
    page.click(".comment a")
    page.click("#edit")
    page.fill("[name=name]", "像素船长")
    page.fill("[name=bio]", "独立游戏爱好者，喜欢收集玩法与海洋探险。")
    page.check('[name=avatar][value="1"]')
    page.click('#editProfile [type=submit]')
    expect(page.locator(".profileBody h1")).to_have_text("像素船长")
    profile = page.url
    page.click('a[href="?tab=following"]')
    expect(page.locator(".person")).to_contain_text("Mori")
    page.click('a[href="?tab=feed"]')
    page.locator(".work").filter(has_text="深海拾光").first.click()
    expect(page.locator("#save")).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".comment").first).to_contain_text("像素船长")
    page.screenshot(path="tmp/v25-detail.png", full_page=True)
    page.once("dialog", lambda d: d.accept())
    page.locator("[data-remove]").first.click()
    expect(page.locator("[data-remove]")).to_have_count(0)
    page.click(".gameButtons a")
    page.frame_locator("iframe").locator("section button").wait_for()
    page.click('.release a[href^="/game/"]')
    page.wait_for_url(detail)
    page.click("#remixGame")
    ready(page)
    page.click("#release")
    expect(page.locator("#release")).to_have_text("取消发布")
    game = page.url.replace("/studio/", "/game/")
    page.goto(game)
    expect(page.locator(".guide")).to_contain_text("Remix 自")
    register(fan, base)
    fan.goto(game)
    fan.click("#like")
    expect(fan.locator("#detailLikes")).to_have_text("1")
    fan.click("#follow")
    expect(fan.locator("#follow")).to_have_text("已关注")
    fan.click(".identity")
    expect(fan.locator(".profileBody")).to_contain_text("1 获赞")
    expect(fan.locator("[data-fans]")).to_have_text("1")
    expect(fan.locator("#edit")).to_have_count(0)
    fits(fan)
    fan.screenshot(path="tmp/v25-mobile.png",full_page=True)
    page.goto(profile)
    expect(page.locator(".work")).to_have_count(1)
    page.screenshot(path="tmp/v25-profile.png",full_page=True)
    page.click('a[href="?tab=fans"]')
    expect(page.locator(".person")).to_have_count(1)
    fan.click("#follow")
    expect(fan.locator("[data-fans]")).to_have_text("0")
    page.click(".rankingLink")
    expect(page.locator(".standing").first).to_be_visible()
    page.screenshot(path="tmp/v25-rankings.png",full_page=True)
    for label in ("点赞榜", "新作榜", "热门榜"):
        page.get_by_text(label, exact=True).click()
        expect(page.locator("[aria-current=page]")).to_have_text(label)
    page.select_option("select", "收集")
    page.wait_for_url("**/rankings?sort=hot&mode=*")
    expect(page.locator(".standing").first).to_contain_text("收集")
    assert all("收集" in item for item in page.locator(".rankInfo").all_text_contents())
    for width in (320,390,720,768,1024):
        fan.set_viewport_size({"width":width, "height":844})
        for path, selector in [("/rankings?sort=new",".standing"), (game.removeprefix(base),".guide"),
                               (profile.removeprefix(base),".work"), ("/",".detailLink")]:
            fan.goto(base+path)
            fan.wait_for_selector(selector)
            fits(fan)
    assert not errors, errors
    print("PASS V2.5 login return, profile, fan graph, feed, reactions, share, comments, play, Remix, rankings, five widths")


if __name__ == "__main__":
    Path("tmp").mkdir(exist_ok=True)
    with sync_playwright() as pw:
        chrome = pw.chromium.launch(channel="chrome")
        try:
            exercise(chrome, os.getenv("TEST_ORIGIN","http://127.0.0.1:4873"))
        finally:
            chrome.close()
