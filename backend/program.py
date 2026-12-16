"""Finite event programs. No model-supplied expressions or identifiers enter JS."""
import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .inference import PlanError, infer

INSTRUCTIONS = """你是游戏逻辑程序员。只返回 JSON {"hint":"玩法提示","rules":[...]}，禁止代码和额外字段。
依据 spec 和 prompt 编写独立事件程序，修改时沿用 previous 中不需改变的机制，出错时依据 feedback 修复。
hint 为玩家可见的简短中文机制说明，最多40字。rules 含1至16条规则，每条格式如
{"on":"collect","every":3,"when":"always","do":"shield","value":2}。
on 可选 start开局、second每秒、collect收集或击碎、hurt受伤、jump跳起、bounce挡板反弹。
every 1..15 整数表示第几次事件的倍数，start 必须1。when 可选 always、lastLife、healthy、unprotected、halfTime。
do 可选 shield无敌秒、heal回血、bonus额外目标分、slow减速秒、magnet吸引星星秒、burst清除危险物、
star生成星、danger生成危险物、orbit环绕危险物、chaser追踪危险物。value 为1..5整数，生成物表示数量。
jump/dodge 生存，其他玩法计数达标。只有 arena 和 hunt 允许生成物和 magnet、burst。
arena 没有默认物品，必须有 second 下 always 的 star 规则且 every=1，保障目标可达。其他玩法引擎已有基础生成。
规则可选字段 after（0..119 整秒，从该时刻起启用）和 minScore（0..30 整数，达到分数才启用），默认0。每N秒只能使用 second 配合 every=N，持续时长使用 value。不要使用不适用的事件。提示必须符合程序。"""


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    on: Literal["start", "second", "collect", "hurt", "jump", "bounce"]
    every: int = Field(ge=1, le=15)
    when: Literal["always", "lastLife", "healthy", "unprotected", "halfTime"]
    do: Literal["shield", "heal", "bonus", "slow", "magnet", "burst", "star", "danger", "orbit", "chaser"]
    value: int = Field(ge=1, le=5)
    after: int = Field(default=0, ge=0, le=119)
    minScore: int = Field(default=0, ge=0, le=30)


class Program(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    hint: str = Field(min_length=1, max_length=40)
    rules: list[Rule] = Field(min_length=1, max_length=16)

    def compile(self, mode):
        conditions = dict(always="true", lastLife="hp===1", healthy="hp>1", unprotected="inv<=0",
                          halfTime="t>=seconds/2")
        lines = ['"use strict";', 'function respond(event, count) {']
        for r in self.rules:
            if r.on == "start" and r.every != 1 or r.on == "bounce" and mode != "breakout" or (
                r.on == "jump" and mode != "jump") or (
                mode in ("jump", "dodge") and (r.on == "collect" or r.do == "bonus")):
                raise PlanError("事件或计分不适用：" + r.on + "/" + r.do)
            if mode not in ("hunt", "arena") and r.do in ("star", "danger", "orbit", "chaser", "magnet", "burst"):
                raise PlanError("此玩法不能生成自由物体或使用磁铁、清屏")
            if (r.on == "start" and (r.after or r.minScore)) or (r.minScore and mode in ("jump", "dodge")):
                raise PlanError("事件条件不可达")
            gate = (f" && t>={r.after}" if r.after else "") + (f" && score>={r.minScore}" if r.minScore else "")
            lines.append(f'  if (event==="{r.on}" && count%{r.every}===0 && {conditions[r.when]}{gate}) '
                         f'effect("{r.do}", {r.value});')
        if mode == "arena" and not any(r.on == "second" and r.do == "star" and r.when == "always"
                                       and r.every == 1 and not r.after and not r.minScore for r in self.rules):
            raise PlanError("arena 必须每秒无条件生成星星")
        return ("\n".join(lines + ["}"]) + "\n").encode()


def local_code(spec, prompt, previous):
    rules, hints = [], []

    def add(on, every, action, value, hint):
        rules.append(dict(on=on, every=every, when="always", do=action, value=value))
        hints.append(hint)

    if previous:
        rules = list(previous["rules"])
        hints.append(previous["hint"])
    elif spec.rule == "arena":
        add("second", 1, "star", 2, "每秒双星")
        add("second", 3, "chaser", 1, "注意追踪者")
    elif spec.rule in ("jump", "dodge"):
        add("second", 8, "slow", 2, "每8秒慢动作")
    elif spec.rule == "breakout":
        add("bounce", 3, "shield", 3, "反弹3次触发护盾")
    else:
        add("collect", 3, "bonus", 1, "每3次收集加1分")
    if "护盾" in prompt and not any(r["do"] == "shield" for r in rules):
        interval = re.search(r"每\s*(\d+)\s*秒", prompt)
        n = min(15, max(1, int(interval[1]))) if interval else 6
        add("second", n, "shield", 2, f"每{n}秒获得护盾")
    if spec.rule in ("hunt", "arena"):
        for term, op in [("磁铁", "magnet"), ("环绕", "orbit"), ("清屏", "burst")]:
            if term in prompt and not any(r["do"] == op for r in rules):
                add("second", 5, op, 2, "每5秒" + term)
    return dict(hint=" · ".join(hints)[:40], rules=rules)


def enforce_timers(program, prompt):
    """Prefer an explicit clock requirement over a guessed collision count."""
    match = re.search(r"每\s*(\d+)\s*秒[^，。；,]{0,12}?护盾", prompt)
    if not match:
        return program
    duration = re.search(r"(\d+)\s*秒", match[0].split("秒",1)[1])
    interval, length = int(match[1]), int(duration[1]) if duration else 2
    if not 1 <= interval <= 15 or not 1 <= length <= 5:
        raise PlanError("护盾支持每 1 至 15 秒触发，持续 1 至 5 秒")
    rules = [r for r in program.rules if not (r.do == "shield" and
             (r.on == "second" or r.every == interval and r.on not in ("start", "hurt")))]
    rules.append(Rule(on="second", every=interval, when="always", do="shield", value=length))
    return Program(hint=f"每 {interval} 秒获得 {length} 秒护盾", rules=rules)


def design(task, spec, prompt, previous, feedback="", rejected=None):
    if task["mode"] == "model":
        raw = infer(task["id"], "Fixer" if feedback else "Coder", INSTRUCTIONS,
                    dict(prompt=prompt, spec=spec.model_dump(), previous=previous, feedback=feedback, rejected=rejected))
    else:
        raw = local_code(spec, prompt if not feedback else "", None if feedback else previous)
    try:
        program = enforce_timers(Program.model_validate(raw), prompt)
        if any(r.after >= spec.seconds or r.minScore >= spec.target for r in program.rules):
            raise PlanError("规则启用条件超出本局时间或得分目标")
        return program
    except ValidationError as exc:
        raise PlanError(json.dumps(exc.errors(include_input=False, include_url=False), ensure_ascii=False)[:380])
