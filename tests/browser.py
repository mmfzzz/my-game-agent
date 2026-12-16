"""Run with python -m tests.browser [--media] [--screenshots]."""
import argparse
import os
import subprocess
from uuid import uuid4

import imageio_ffmpeg
from playwright.sync_api import sync_playwright

BASE = os.environ.get("TEST_ORIGIN", "http://127.0.0.1:4273")
DESKTOP = {"width": 1360, "height": 920}


def check(page, screenshots):
    def capture(name):
        if screenshots:
            page.screenshot(path=f"docs/{name}.jpg", full_page=name == "home")

    page.goto(BASE)
    page.locator(".card").first.wait_for()
    page.wait_for_timeout(400)
    capture("home")
    links = page.locator(".card").evaluate_all("links=>links.map(a=>a.href)")
    assert len(links) >= 6
    page.set_viewport_size({"width": 390, "height": 850})
    capture("mobile")
    assert page.evaluate("document.body.scrollWidth <= innerWidth")
    page.set_viewport_size(DESKTOP)
    for path in links:
        page.goto(path)
        start = page.frame_locator("iframe").get_by_text("开始游戏")
        start.click()
        page.keyboard.press("Space")
        page.wait_for_timeout(550)
        assert not start.is_visible()
    capture("play")
    page.route("**/manifest.json", lambda route: route.abort())
    page.reload()
    page.get_by_text("重试").wait_for()
    page.unroute("**/manifest.json")
    page.get_by_text("重试").click()
    page.frame_locator("iframe").get_by_text("开始游戏").wait_for()
    page.goto(BASE + "/create")
    page.wait_for_url("**/login")
    print(f"PASS mobile layout, {len(links)} games, missing manifest, retry and auth")


def media(page):
    page.goto(BASE + "/register")
    page.fill("[name=email]", f"{uuid4()}@example.org")
    page.fill("[name=password]", str(uuid4()))
    page.click("form button")
    page.fill("textarea", "《梦中海》潜艇在 25 秒内收集 8 个星星")
    video = subprocess.check_output([
        imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-f", "lavfi", "-i",
        "testsrc2=size=320x180:rate=20", "-t", "2", "-c:v", "libx264", "-movflags",
        "frag_keyframe+empty_moov", "-f", "mp4", "pipe:1",
    ])
    page.set_input_files("[type=file]", dict(name="waves.mp4", mimeType="video/mp4", buffer=video))
    page.click("#generate")
    page.wait_for_selector("#publish:enabled")
    frame = page.frame_locator("iframe")
    frame.get_by_text("开始游戏").click()
    page.wait_for_timeout(550)
    size, elapsed, paused = frame.locator("video").evaluate("v=>[v.videoWidth,v.currentTime,v.paused]")
    assert size == 320 and elapsed > 0 and not paused
    page.click("#clear")
    assert page.locator("[type=file]").evaluate("f=>f.files.length") == 0
    print("PASS MP4 upload, playback and removal")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--media", action="store_true")
    parser.add_argument("--screenshots", action="store_true")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(viewport=DESKTOP)
        page.set_default_timeout(60000)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        check(page, args.screenshots)
        if args.media:
            media(page)
        assert not errors, errors
        browser.close()
