"""V2.3 browser check. This test refuses to create paid tasks."""
import os
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from tests.test_multimodal import clip


def check(page, base):
    if page.request.get(base+"/api/me").json()["mode"]!="local":
        raise RuntimeError("使用独立本地规则实例")
    errors = []
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(base+"/register")
    page.fill("[name=email]",f"studio-{uuid4().hex[:8]}@example.org")
    page.fill("[name=password]",str(uuid4()))
    page.click("form button")
    page.fill("textarea","《云端邮局》花园里的粉色兔子，40秒接住8颗星星，3条命。")
    page.click("#gen-actor")
    page.click("#gen-background")
    page.select_option("#useAs","reference")
    page.set_input_files("[type=file]",dict(name="分镜.mp4",mimeType="video/mp4",buffer=clip()))
    expect(page.locator("#slots")).to_contain_text("分镜.mp4")
    page.click("#generate")
    page.wait_for_selector("#publish:enabled, #retry")
    assert page.locator("#publish:enabled").count(),page.locator("#viewer").inner_text()
    expect(page.locator(".artReport")).to_contain_text("4 张关键帧")
    expect(page.locator(".artReport")).to_contain_text("浏览器加载与试玩通过")
    frame = page.frame_locator("iframe")
    frame.locator("section button").click()
    frame.locator("#pause").click()
    assert frame.locator("canvas").evaluate("() => actor.naturalWidth===128 && backdrop.naturalWidth===960 && !video.src")
    frame.locator("#pause").click()
    page.wait_for_timeout(240)
    page.locator(".stage").screenshot(path="tmp/v23-stage.png")
    page.locator(".artReport").screenshot(path="tmp/v23-report.png")
    page.locator(".artTools").screenshot(path="tmp/v23-controls.png")
    page.click("#new")
    page.click("#library")
    expect(page.locator("#assetsGrid article")).to_have_count(3)
    page.locator("#mediaLibrary").screenshot(path="tmp/v23-library.png")
    page.set_viewport_size({"width":390,"height":844})
    assert page.locator("#mediaLibrary").evaluate("el=>el.scrollWidth<=el.clientWidth")
    page.locator("#assetsGrid article").filter(has_text="角色 ·").locator("[data-role=actor]").click()
    page.click("#library")
    page.locator("#assetsGrid article").filter(has_text="分镜.mp4").locator("[data-role=background]").click()
    page.fill("textarea","经营咖啡店，60秒完成6单")
    page.click("#generate")
    page.wait_for_selector("#publish:enabled, #retry")
    assert page.locator("#publish:enabled").count(),page.locator("#viewer").inner_text()
    assert frame.locator("#merchant").evaluate("el=>el.naturalWidth===128")
    assert frame.locator("video").evaluate("el=>el.videoWidth===320")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.click("#publish")
    page.wait_for_url(base+"/")
    page.locator(".card").first.click()
    expect(frame.locator("#merchant")).to_be_visible()
    frame.locator("section button").click()
    assert not errors,errors
    print("PASS V2.3 video reference, generation, gallery, reuse, mobile, publish and play")


if __name__=="__main__":
    Path("tmp").mkdir(exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome")
        page=browser.new_page(viewport={"width":1440,"height":960})
        page.set_default_timeout(30000)
        check(page,os.getenv("TEST_ORIGIN","http://127.0.0.1:4673"))
        browser.close()
