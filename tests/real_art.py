"""Opt-in only. Synthetic inputs, never transmit images. Hard cap across both tasks."""
import argparse
import json
import os
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

import httpx

from backend import config, db, media, store, worker
from backend.inference import PlanError
from tests.test_multimodal import clip


def run():
    calls = 0
    lock = threading.Lock()
    post = httpx.post
    url = "https://api.deepseek.com"

    def bounded(endpoint, **kwargs):
        nonlocal calls
        encoded = json.dumps(kwargs["json"])
        if endpoint != url+"/chat/completions" or "image_url" in encoded or "base64," in encoded:
            raise RuntimeError("不允许发送图片或切换端点")
        with lock:
            if calls>=8:
                raise PlanError("模型预算已用完，真实回归最多八次")
            calls+=1
        return post(endpoint,**kwargs)

    key = os.environ.get("DEEPSEEK_API_KEY")
    if not key:
        raise RuntimeError("需要 DEEPSEEK_API_KEY")
    out = Path("tmp")
    out.mkdir(exist_ok=True)
    report = []
    with tempfile.TemporaryDirectory() as folder, patch.multiple(
        config, DATA=Path(folder), MODEL_KEY=key, MODEL_BASE=url, MODEL_NAME="deepseek-flash",
        MODEL_API="chat", VISION=False, QA_DIR=""
    ), patch.object(httpx,"post",bounded):
        db.initialize()
        db.execute("INSERT INTO users(id,name) VALUES('test','test')")
        ref = media.save("test",clip(),"mp4","合成测试片段")["id"]
        for prompt,reference in [
            ("《云端邮局》粉色兔子在晨光花园，40秒接住8颗星星，3条命。",""),
            ("《潮汐工坊》海底潜艇经营咖啡店，制作拿铁，60秒完成6单。参考视频的色彩。",ref),
        ]:
            with db.connect(write=True) as conn:
                tid = worker.submit(conn,"test",prompt,mode="model")
                doc = dict(slots=dict(actor="generate",background="generate",reference=reference),vision=False)
                conn.execute("INSERT INTO artwork VALUES(?,?)",(tid,json.dumps(doc)))
            worker.build(worker.claim())
            task = db.one("SELECT state,error FROM tasks WHERE id=?",tid)
            art = media.document(tid)
            usage = db.rows("SELECT role,model,incoming,outgoing,usd FROM usage WHERE task=?",tid)
            record = dict(prompt=prompt,**task,usage=usage,**{k:art.get(k) for k in
                ("method","design","sprite","checks","warning","sent")})
            if task["state"]=="succeeded":
                record["metrics"] = json.loads(db.one("SELECT document FROM evaluations WHERE task=?",tid)["document"])["attempts"][-1]["metrics"]
                for name in ("actor.png","background.png"):
                    (out/f"sample{len(report)}-{name}").write_bytes(store.get(f"games/{tid}/{name}"))
            report.append(record)
            print(task,art.get("method"),"total calls",calls,flush=True)
            (out/"v23-model.json").write_text(json.dumps(dict(calls=calls,results=report),ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    assert all(r["state"]=="succeeded" and r["method"]=="文本模型设计" and r["sent"] is False for r in report)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--allow-paid",action="store_true",required=True)
    parser.parse_args()
    run()
