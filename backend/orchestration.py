"""The model supplies an objective and specialist briefs. Only trusted jobs run."""
import json
import re
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import db
from .inference import PlanError, infer
from .planner import MODES


class Phase(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=6)
    pace: float = Field(ge=.75, le=1.35)
    extra: int = Field(ge=0, le=3)


def pacing(task, spec, mission, prompt, prior):
    count = mission.stages
    if prior and len(prior) == count and mission.reuse:
        return prior
    if task["mode"] == "model":
        response = infer(task["id"], "Pacing",
            """你是游戏节奏设计师。只输出 JSON {"phases":[{"title":"开场","pace":0.9,"extra":0}]}。
            按 count 给出恰好相应数量的等时长阶段，各阶段名称 1..6 字。经营游戏调整每单额外金币 extra 0..3 整数，
            pace 固定为1。其他游戏调整移动节奏 pace 0.75..1.35，extra 为0。根据创意设计有变化的难度曲线。""",
            dict(count=count, spec=spec.model_dump(), prompt=prompt, objective=mission.objective, prior=prior))
        raw = response.get("phases")
    else:
        names = ["开场", "升温", "高峰", "冲刺"]
        raw = [dict(title=names[i], pace=round(.85+.4*i/(count-1), 2), extra=i) for i in range(count)]
    if not isinstance(raw, list) or len(raw) != count:
        raise PlanError("节奏设计返回的阶段数不符")
    try:
        phases = [Phase.model_validate(entry) for entry in raw]
    except ValidationError:
        raise PlanError("阶段名称、速度或奖励超出运行范围") from None
    return [dict(title=p.title, pace=1 if spec.rule=="workshop" else p.pace,
                 extra=p.extra if spec.rule=="workshop" else 0) for p in phases]


def program_role(spec, mission, prior, prompt):
    # Never carry a previous compiler across incompatible modes. Explicit requests
    # for new mechanics override an over-eager reuse decision.
    if prior and mission.reuse and not re.search("护盾|磁铁|追踪|合成|配方|升级|奖励|连击|道具|解锁", prompt):
        if all(r.get("after", 0) < spec.seconds and r.get("minScore", 0) < spec.target
               for r in prior.get("rules", [])):
            return "Reuse"
    return "Economy" if spec.rule == "workshop" else "Coder"


class Workflow:
    def __init__(self, tid, spec, mission, log):
        self.tid = tid
        self.log = log
        target = (f"交付 {spec.target} 单" if spec.rule == "workshop" else
                  "生存至倒计时结束" if spec.rule in ("jump", "dodge") else f"达到 {spec.target} 分")
        self.document = {
            "objective": mission.objective or MODES[spec.rule] + " · " + target,
            "brief": mission.brief,
            "requirements": {"mode": MODES[spec.rule], "seconds": spec.seconds, "goal": target,
                             "lives": None if spec.rule == "workshop" else spec.lives,
                             "stages": mission.stages},
            "nodes": [],
        }
        self.jobs = {}

    def add(self, name, label, needs, run):
        if name in self.jobs or not set(needs).issubset(self.jobs):
            raise ValueError("任务未按依赖顺序注册")
        self.jobs[name] = run
        self.document["nodes"].append(dict(name=name, label=label, needs=list(needs), state="pending"))

    def save(self):
        db.execute("""INSERT INTO workflows(task,document) VALUES(?,?)
                    ON CONFLICT(task) DO UPDATE SET document=excluded.document""",
                   self.tid, json.dumps(self.document, ensure_ascii=False))

    def run(self):
        nodes = self.document["nodes"]
        results, running = {}, {}
        failure = None
        self.log("Director", "任务拆分 · " + " / ".join(n["label"] for n in nodes))
        self.save()
        # The scheduler is the only writer of graph state. Each job sees only
        # completed dependencies, never a concurrently mutated results mapping.
        with ThreadPoolExecutor(max_workers=3, thread_name_prefix="specialist") as pool:
            while True:
                for node in nodes:
                    if node["state"] != "pending":
                        continue
                    if failure:
                        node["state"] = "skipped"
                    elif len(running) < 3 and all(key in results for key in node["needs"]):
                        args = {key: results[key] for key in node["needs"]}
                        node.update(state="running", started=db.now())
                        running[pool.submit(self.jobs[node["name"]], args)] = node
                self.save()
                if not running:
                    break
                done, _ = wait(running, return_when=FIRST_COMPLETED)
                for future in done:
                    node = running.pop(future)
                    node.update(finished=db.now())
                    try:
                        results[node["name"]] = future.result()
                        node["state"] = "done"
                    except Exception as exc:
                        node["state"] = "failed"
                        failure = failure or exc
        if failure:
            raise failure
        return results
