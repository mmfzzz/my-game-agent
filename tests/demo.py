"""Record the actual UI and include the corresponding SQLite row and container logs."""
import os
import subprocess
import time
from pathlib import Path
from uuid import UUID, uuid4

import imageio_ffmpeg
from playwright.sync_api import sync_playwright

from .browser import BASE

QUERY = """SELECT g.id,title,name AS creator,plays,datetime(published/1000,'unixepoch') AS published_utc,
           mode,state,step,asset,manifest,json_extract(spec,'$.rule') AS rule,
           (SELECT turn FROM revisions WHERE task=g.id) AS revision,
           (SELECT sum(incoming+outgoing) FROM usage WHERE task=g.id) AS tokens,
           (SELECT report FROM checks WHERE task=g.id ORDER BY at DESC LIMIT 1) AS qa FROM games g JOIN users u ON g.owner=u.id
           JOIN tasks t ON t.id=g.id JOIN versions v ON v.game=g.id AND v.version=(SELECT MAX(version) FROM versions WHERE game=g.id) WHERE g.id=?"""


def docker(*args):
    return subprocess.check_output(["docker", *args], encoding="utf-8").strip()


def evidence(gid):
    # A temporary single-container deployment may be selected for a clean recording.
    container = os.getenv("TEST_CONTAINER")
    web = ["exec", container] if container else ["compose", "exec", "-T", "web"]
    sql = docker(*web, "python", "-c",
                 "import json,sys; from backend.db import one; "
                 "print(json.dumps(one(sys.argv[1],sys.argv[2]),ensure_ascii=False,indent=2))",
                 QUERY, str(UUID(gid)))

    def logs(service):
        if container:
            return docker("logs", "--tail", "180", container).splitlines()
        return docker("compose", "logs", "--no-color", "--no-log-prefix", "--tail", "180", service).splitlines()

    web_logs = logs("web")
    requests = "\n".join([s for s in web_logs if s.startswith(("[web]", "[api]"))][-13:])
    tasks = "\n".join(s for s in web_logs if s.startswith("[worker]") and gid in s)
    files = "\n".join([s for s in logs("objects") if s.startswith("[objects]") and gid in s][-5:])
    assert requests and tasks and files and gid in sql
    Path("docs/verification.txt").write_text("\n\n".join([sql, requests, tasks, files]), encoding="utf-8", newline="\n")
    return sql, requests, "\n".join(tasks.splitlines()[-6:]) + "\n\n" + files


def record(page, stream):
    def capture(frames=1):
        stream.write(page.screenshot(type="jpeg", quality=92) * frames)

    def pause(seconds=2):
        page.wait_for_timeout(300)
        capture(seconds * 10)

    def show(title, description, body):
        page.set_content("""<body style="margin:0;background:#151627;color:white;font:22px system-ui;
          padding:58px 68px"><b style="color:#ff9064">PIXELPORT　 /　 PYTHON BACKEND</b><h1></h1>
          <p style="color:#c3c7e7"></p><pre style="font:18px/1.5 Consolas,monospace;background:#22243b;
          padding:28px;border-radius:14px;white-space:pre-wrap;word-break:break-all"></pre></body>""")
        for tag, text in [("h1", title), ("p", description), ("pre", body)]:
            page.locator(tag).evaluate("(el,text)=>el.textContent=text", text)
        pause(5)

    email = f"demo{uuid4().hex[:6]}@example.org"
    password = str(uuid4())

    def credentials():
        page.fill("[name=email]", email)
        page.fill("[name=password]", password)
        pause()
        page.click("form button.primary")
        page.wait_for_selector("#generate")

    page.goto(BASE)
    page.wait_for_selector(".card")
    pause(3)
    page.click('a[href="/login"]')
    page.click('a[href="/register"]')
    credentials()
    page.click("#logout")
    page.click('a[href="/login"]')
    credentials()
    page.reload()
    page.fill("textarea", "《熔金小队》橙色太空打砖块，挡板反弹弹球，45 秒获得 8 分，3 条命。标题必须是熔金小队。")
    sprite = page.context.new_page()
    sprite.set_viewport_size({"width": 64, "height": 64})
    sprite.set_content("""<style>body{margin:0}div{position:absolute;left:4px;top:10px;width:56px;height:42px;
      background:#ffb522;box-shadow:inset 0 -6px #f0642d;border-radius:10px}p{background:#27193b;color:aqua;
      text-align:center;font:bold 18px monospace;margin:6px;border-radius:7px}</style><div><p>• •</p></div>""")
    png = sprite.screenshot(omit_background=True)
    sprite.close()
    page.set_input_files("[type=file]", dict(name="robot.png", mimeType="image/png", buffer=png))
    pause(3)
    def generate(turn):
        page.click("#generate")
        deadline = time.monotonic() + 600
        page.wait_for_selector(f"#status small:text('V{turn} ')")
        while not page.locator("#publish:enabled").count():
            if page.locator("#retry").count() or time.monotonic() > deadline:
                raise RuntimeError(page.locator("#viewer").inner_text())
            capture(2)
            page.wait_for_timeout(430)
        assert page.locator(".turn").count() == turn
        pause(2)

    generate(1)
    page.fill("textarea", "改为 55 秒，增加每 6 秒触发 2 秒护盾的机制，保留原名、玩法、素材和其他设定。")
    pause(2)
    generate(2)
    if page.locator(".meter").count():
        page.locator(".meter summary").click()
    page.locator("#logs").scroll_into_view_if_needed()
    pause(3)
    page.evaluate("scrollTo(0,0)")
    page.screenshot(path="docs/create.jpg", full_page=True)
    pause(4)
    page.locator("#logs").scroll_into_view_if_needed()
    pause(3)
    frame = page.frame_locator("iframe")
    frame.get_by_text("开始游戏").click()
    page.keyboard.down("ArrowRight")
    for _ in range(15):
        capture()
    page.keyboard.up("ArrowRight")
    page.click("#publish")
    page.wait_for_url(BASE + "/")
    card = page.locator(".card").first
    card.scroll_into_view_if_needed()
    pause(3)
    assert card.locator("h3").inner_text() == "熔金小队"
    path = card.get_attribute("href")
    page.click("#logout")
    page.wait_for_selector('a[href="/login"]')
    card.scroll_into_view_if_needed()
    pause()
    card.click()
    page.wait_for_url(BASE + path)
    start = frame.get_by_text("开始游戏")
    start.wait_for()
    pause()
    start.click()
    for i in range(72):
        if i % 12 == 0:
            page.keyboard.up("ArrowRight" if i % 24 else "ArrowLeft")
            page.keyboard.down("ArrowLeft" if i % 24 else "ArrowRight")
        capture()
    sql, requests, tasks = evidence(path.rsplit("/", 1)[1])
    page.goto("about:blank")
    show("数据库中的发布记录", "SQLite　/　games × users × tasks × versions", sql)
    show("静态页面与 API", "FastAPI　/　首页访问、加载游戏和游玩计数", requests)
    show("生成任务与独立对象服务", "Worker 与对象服务日志　/　相同任务 ID 对应同一作品", tasks)


if __name__ == "__main__":
    temp = Path("PixelPort-demo.tmp.mp4")
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-framerate", "10",
               "-f", "image2pipe", "-vcodec", "mjpeg", "-i", "pipe:0", "-c:v", "libx264",
               "-preset", "veryfast", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(temp)]
    with sync_playwright() as pw, subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        browser = pw.chromium.launch(channel="chrome")
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.set_default_timeout(35000)
        record(page, encoder.stdin)
        browser.close()
    if encoder.returncode:
        raise RuntimeError("FFmpeg 编码失败")
    temp.replace("PixelPort-demo.mp4")
    print("PASS registration, login, creation, image, preview, publication, guest play, DB and logs")
