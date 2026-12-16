"""Explicitly opted-in, three prompt DeepSeek regression for a disposable Compose project."""
import argparse
import json
import time
from pathlib import Path
from uuid import uuid4

import httpx

PROMPTS = [
    "《极光接力》企鹅接住冰晶，40秒接住8颗，3条命，每6秒触发2秒护盾。",
    "《晨曦农场》经营农场，收割小麦磨粉，交付订单赚取金币升级设备。60秒内完成6单，分2个阶段。",
    "《星桥》太空打砖块，60秒达到6分，4条命，反弹3次获得2秒护盾。",
]


def run(client, report):
    identity = client.get("/api/me").raise_for_status().json()
    if (identity["mode"], identity["model"]) != ("model", "deepseek-flash"):
        raise RuntimeError("需要专用的 DeepSeek Flash 回归环境")
    client.post("/api/register", json=dict(email=f"reg-{uuid4().hex[:10]}@example.org",
                                           password=str(uuid4()))).raise_for_status()
    for prompt in PROMPTS:
        task = client.post("/api/tasks",json=dict(prompt=prompt)).raise_for_status().json()
        for _ in range(500):
            data = client.get("/api/tasks/"+task["id"]).raise_for_status().json()
            if data["state"] in ("succeeded","failed"):
                break
            time.sleep(2)
        evidence = {key:data[key] for key in ("id","prompt","mode","state","error","usage","evaluation")}
        report.append(evidence)
        print(task["id"], data["state"], data["error"], len(data["usage"]),flush=True)
        if data["state"] not in ("failed","succeeded"):
            raise RuntimeError("任务超时，停止下一次创建")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--allow-paid",action="store_true",required=True)
    parser.parse_args()
    report=[]
    try:
        with httpx.Client(base_url="http://127.0.0.1:4573", headers={"X-Orbit":"1"}, trust_env=False) as client:
            run(client,report)
    finally:
        Path("tmp").mkdir(exist_ok=True)
        Path("tmp/v22-deepseek.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8",newline="\n")
    assert all(d["state"]=="succeeded" and d["evaluation"]["status"]=="passed" for d in report)
