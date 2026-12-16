"""End-to-end exercise of the studio. Only run against the disposable offline stack."""
import os
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright


def register(page,base):
    page.goto(base+"/register")
    page.fill("[name=email]",f"pixel-{uuid4().hex[:6]}@example.org")
    page.fill("[name=password]",str(uuid4()))
    page.click("form button")
    page.wait_for_selector("#saveNote")


def ready(page,previous=None):
    if previous:
        page.wait_for_function("old => location.href !== old",arg=previous)
    page.wait_for_selector("#properties, .workspace [role=status] h3:text('此版本未通过验收')",timeout=40000)
    assert page.locator("#properties").count(),page.locator("main").inner_text()
    page.frame_locator("iframe").locator("section button").wait_for()


def exercise(browser,base):
    author = browser.new_page(viewport={"width":1390,"height":1000})
    other = browser.new_page(viewport={"width":390,"height":844})
    errors = []
    for page in (author,other):
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.set_default_timeout(20000)
    if author.request.get(base+"/api/me").json()["mode"]!="local":
        raise RuntimeError("请使用本地规则模式")
    register(author,base)
    prompt = "《极光漂流》企鹅在冰川里接住8颗冰晶，40秒，3条命。"
    author.fill("textarea",prompt)
    author.click("#gen-actor")
    author.click("#saveNote")
    expect(author.locator("#noteBar span")).to_contain_text("已保存")
    author.click("#noteBar a")
    author.locator(".noteCard a").click()
    expect(author.locator("textarea")).to_have_value(prompt)
    expect(author.locator("#gen-actor")).to_have_attribute("aria-pressed","true")
    author.click("#generate")
    author.wait_for_selector("#publish:enabled")
    author.click("#viewer .studioLink")
    ready(author)
    first=author.url
    author.fill("[name=seconds]","55")
    author.fill("[name=title]","极光漂流 · 暮色")
    author.select_option("[name=scene]","2")
    author.click("#saveVersion")
    ready(author,first)
    second=author.url
    expect(author.locator("#differences")).to_contain_text("55")
    expect(author.locator("#differences")).to_contain_text("40")
    author.click("#release")
    expect(author.locator("#release")).to_have_text("取消发布")
    author.check("#share")
    expect(author.locator("#share")).to_be_enabled()
    author.screenshot(path="tmp/v24-editor.png",full_page=True)
    author.locator("#revisionList a").last.click()
    ready(author,second)
    author.once("dialog",lambda d:d.accept())
    author.click("#restore")
    ready(author,first)
    expect(author.locator("[name=seconds]")).to_have_value("40")
    expect(author.locator("#revisionList a")).to_have_count(3)
    author.select_option("#compareTo",second.rsplit("/",1)[1])
    expect(author.locator("#differences")).to_contain_text("55")
    author.once("dialog",lambda d:d.accept())
    author.click("#archive")
    author.wait_for_url(base+"/studio#archive")
    author.locator(".projectCard").click()
    author.click("#archive")
    author.wait_for_url(base+"/studio")
    expect(author.locator(".projectCard")).to_have_count(1)
    author.click('[data-tab="2"]')
    expect(author.locator(".projectCard")).to_have_attribute("href",second.removeprefix(base))
    author.click('[data-tab="1"]')
    expect(author.locator(".projectCard")).to_contain_text("草稿")
    author.fill(".search input","没有此标题")
    expect(author.locator(".projectCard")).to_have_count(0)
    author.fill(".search input","极光")
    expect(author.locator(".projectCard")).to_have_count(1)
    register(other,base)
    other.goto(second.replace("/studio/","/play/"))
    other.click("#remixGame")
    ready(other)
    expect(other.locator(".studioTitle")).to_contain_text("Remix 自")
    assert other.evaluate("document.documentElement.scrollWidth<=innerWidth")
    other.screenshot(path="tmp/v24-mobile.png",full_page=True)
    other.click("#release")
    expect(other.locator("#release")).to_have_text("取消发布")
    other.click(".release a")
    expect(other.locator(".release")).to_contain_text("Remix 自")
    other.locator(".release a[href^='/play/']").click()
    expect(other).to_have_url(second.replace("/studio/","/play/"))
    author.goto(base+"/")
    for title in ("深海拾光","落日狐途"):
        author.locator(".tile").filter(has=author.locator('a[href^="/profile/seed-"]')).locator(
            ".card").filter(has_text=title).first.click()
        author.click("#remixGame")
        ready(author)
        author.goto(base+"/")
    author.click("nav a[href='/studio']")
    expect(author.locator(".projectCard")).to_have_count(3)
    author.screenshot(path="tmp/v24-projects.png",full_page=True)
    author.click('[data-tab="3"]')
    expect(author.locator(".projectCard")).to_have_count(2)
    author.click('[data-tab="5"]')
    author.once("dialog",lambda d:d.accept())
    author.click("[data-delete]")
    expect(author.locator(".noteCard")).to_have_count(0)
    assert not errors,errors
    print("PASS V2.4 briefs, parameter edit, comparison, rollback, publish, archive, Remix, provenance, mobile")


if __name__=="__main__":
    Path("tmp").mkdir(exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome")
        try:
            exercise(browser,os.getenv("TEST_ORIGIN","http://127.0.0.1:4773"))
        finally:
            browser.close()
