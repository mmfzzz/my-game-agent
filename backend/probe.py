"""Offline browser validation. One fresh browser per candidate."""
import json
import mimetypes
import os
import time
from pathlib import Path

from playwright.sync_api import sync_playwright


def probe(files):
    files = dict(files)
    requirements = json.loads(files.pop('expected.json', b'[]'))
    errors = []
    metrics = {}
    origin, shell = "http://bundle.test/", "http://preview.test/"
    csp = ("default-src 'none'; script-src 'self'; img-src 'self' data:; media-src 'self'; "
           "style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; sandbox allow-scripts")

    def serve(route):
        url = route.request.url
        if url == shell:
            return route.fulfill(content_type="text/html", body=f"""<script>
            onmessage=e=>{{if(e.data.type==='fail') document.title='fail';
            else if(e.data.type==='ready') document.title='ready'}}</script>
            <iframe sandbox="allow-scripts" width="720" height="405" src="{origin}index.html"></iframe>""")
        key = url.removeprefix(origin)
        if not url.startswith(origin) or key not in files:
            errors.append("资源请求被拒绝")
            return route.abort()
        return route.fulfill(body=files[key], headers={"Content-Security-Policy": csp},
                             content_type=mimetypes.guess_type(key)[0] or "application/octet-stream")

    with sync_playwright() as pw:
        options = dict(executable_path=os.environ["CHROMIUM"]) if os.getenv("CHROMIUM") else dict(channel="chrome")
        browser = pw.chromium.launch(**options, args=["--disable-dev-shm-usage", "--mute-audio"])
        try:
            page = browser.new_page(service_workers="block")
            page.set_default_timeout(5500)
            page.on("pageerror", lambda exc: errors.append(str(exc)[:140]))
            page.on("console", lambda m: errors.append(m.text[:140]) if m.type == "error" else None)
            page.route("**/*", serve)
            page.goto(shell, wait_until="domcontentloaded")
            page.wait_for_function("document.title !== ''")
            if page.title() != "ready":
                return dict(ok=False, report="素材解码或首帧失败")
            frame = page.frames[1]
            frame.locator("section button").click()
            if frame.evaluate("level.rule === 'workshop'"):
                frame.locator("#actions button:enabled").first.click()
                page.wait_for_timeout(280)
                valid = frame.evaluate("""running && elapsed>0 && state.moves===1 &&
                    state.stock.some(n=>n>0) && state.stock.every(n=>n>=0)""")
                if not valid:
                    errors.append("经营游戏未启动或初始生产无效")
                report = "Chromium · workshop · 生产操作、库存变化与时钟正常"
            else:
                page.keyboard.down("ArrowRight")
                page.keyboard.press("Space")
                for _ in range(48):
                    if errors or frame.evaluate("typeof t==='number' && (t>0.36 || (!playing && t>0))"):
                        break
                    page.wait_for_timeout(45)
                else:
                    errors.append("游戏时钟停止")
                page.keyboard.up("ArrowRight")
                state = frame.evaluate("""() => [playing, t, x, y, hp, score, rule, counts.start,
                  document.querySelector('section').hidden, typeof respond]""")
                running, elapsed, x, y, hp, score, rule, started, hidden, logic = state
                early_win = frame.evaluate("!playing && scored && score>=level.target && t>0")
                if not (((running and hidden) or early_win) and started == 1 and logic == "function" and
                        0 <= x <= 720 and 0 <= y <= 405 and hp > 0 and score >= 0):
                    errors.append("启动、数值或画面异常")
                if (rule == "jump" and y >= 329) or (rule != "jump" and x <= 360):
                    errors.append("键盘操作没有改变角色位置")
                frame.evaluate("""() => { for(let i=0;i<110 && playing;i++) tick(1/60); draw() }""")
                if page.title() == "fail":
                    errors.append("游戏循环异常")
                report = f"Chromium · {rule} · 启动、移动、时钟及绘制正常 · {elapsed:.2f}s"
            if not errors:
                script = Path(__file__).with_name("playtest.js").read_text(encoding="utf-8")
                metrics = frame.evaluate(script, requirements)
                errors.extend(metrics.pop("errors"))
                if not metrics["wins"]:
                    errors.append("自动试玩未通关，请降低操作难度，保留用户的目标、时限和生命")
                report += f" · 主动策略 {metrics['wins']}/2 通关 · {metrics['difficulty']}"
        except Exception as exc:
            errors.append(str(exc).splitlines()[0][:140])
        finally:
            browser.close()
    return dict(ok=not errors, report=" / ".join(errors[:3]) if errors else report, metrics=metrics)


def main():
    jobs = Path("/jobs")
    while True:
        for path in jobs.glob("*/ready"):
            folder = path.parent
            try:
                path.unlink()
                try:
                    result = probe({f.name: f.read_bytes() for f in folder.iterdir() if f.is_file()})
                except Exception as exc:
                    result = dict(ok=False, report="QA 环境错误 " + type(exc).__name__)
                tmp = folder / "result.tmp"
                tmp.write_text(json.dumps(result))
                tmp.replace(folder / "result.json")
                print(folder.name, result["report"], flush=True)
            except OSError:
                continue
        time.sleep(.15)


if __name__ == "__main__":
    main()
