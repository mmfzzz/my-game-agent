"""Compile a bounded resource economy. Model strings are display data only."""
import json
import re

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .inference import PlanError, infer


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Action(Strict):
    label: str = Field(min_length=1, max_length=8)
    delta: list[int] = Field(min_length=1, max_length=4)
    reward: int = Field(default=0, ge=0, le=5)
    upgrade: int = Field(default=0, ge=0, le=10)


class Economy(Strict):
    hint: str = Field(min_length=1, max_length=40)
    resources: list[str] = Field(min_length=1, max_length=4)
    actions: list[Action] = Field(min_length=2, max_length=6)

    @model_validator(mode="after")
    def reachable(self):
        names = self.resources
        if any(not 1 <= len(n) <= 6 for n in names) or len(names) != len(set(names)):
            raise ValueError("资源需唯一且不超过 6 字")
        if len({a.label for a in self.actions}) != len(self.actions):
            raise ValueError("操作名称不能重复")
        if not any(a.reward for a in self.actions):
            raise ValueError("至少需要一项交付订单")
        # Each action can consume only earlier resources. This proves all orders
        # can be produced repeatedly from empty stock, without cyclic recipes.
        available = set()
        for a in self.actions:
            if len(a.delta) != len(names) or any(abs(n) > 5 for n in a.delta):
                raise ValueError("每项操作的 delta 须与资源一一对应，值为 -5 到 5")
            spent = {i for i, n in enumerate(a.delta) if n < 0}
            made = {i for i, n in enumerate(a.delta) if n > 0}
            if a.upgrade:
                if a.reward or any(a.delta):
                    raise ValueError("升级只能消耗金币")
            elif not spent <= available or (a.reward and (made or not spent)) or (not a.reward and not made):
                raise ValueError("先提供采集和合成，再使用已有资源交付订单")
            if made & available:
                raise ValueError("一种资源只能有一种生产方式")
            available.update(made)
        if len(available) != len(names):
            raise ValueError("有资源缺少生产途径")
        return self

    def compile(self, mode):
        if mode != "workshop":
            raise PlanError("经济程序与运行环境不匹配")
        lines = ['"use strict";', 'function transact(index, state) {', '  switch(index) {']
        for i, a in enumerate(self.actions):
            lines.append(f"    case {i}:")
            if a.reward:
                lines.append(f"      if (state.order !== {i}) return false;")
            if a.upgrade:
                lines.append(f"      if (state.coins < {a.upgrade} || state.tier >= 3) return false;")
                lines.append(f"      state.coins -= {a.upgrade}; state.tier++;")
            for j, n in enumerate(a.delta):
                if n < 0:
                    lines.append(f"      if (state.stock[{j}] < {-n}) return false;")
            for j, n in enumerate(a.delta):
                if n:
                    lines.append(f"      state.stock[{j}] = Math.min(999, state.stock[{j}] + ({n}));")
            if a.reward:
                lines.append(f"      state.coins += {a.reward} + state.tier + state.extra; state.sales++;")
            lines.append("      return true;")
        return ("\n".join(lines + ["    default: return false;", "  }", "}"])+"\n").encode()


SCHEMA = """你设计资源生产、合成、交付订单和升级的经营游戏。只输出 JSON，所有文字是展示数据，不得输出代码。
例 {"hint":"采豆、冲煮、按订单交付","resources":["咖啡豆","拿铁"],"actions":[
{"label":"采豆","delta":[2,0]},{"label":"冲煮","delta":[-1,1]},
{"label":"交付拿铁","delta":[0,-1],"reward":2},{"label":"升级","delta":[0,0],"upgrade":3}]}。
请根据任务独立设计，保留未要求修改的机制。资源 1..4 种各 1..6 字，操作 2..6 种各 1..8 字，名称唯一，提示 1..40 字。
delta 与 resources 等长，整数 -5..5，负数消耗，正数生产。初始库存为零，必须从免费生产开始，按依赖排序，
每种资源只可由一种操作生产，消耗已生产资源。交付操作必须只消耗资源且 reward 为 1..5，至少一项。
多个交付操作随机形成订单队列。upgrade 为花费的金币 1..10，升级操作 delta 全零，每级增加1金币收益。
目标是完成 spec.target 个订单，注意限时可达。禁止额外字段。"""


def local_shop(prompt, previous):
    if previous and not re.search("农场|烘焙|咖啡|面包|工厂", prompt):
        return previous
    if re.search("农场|种植|农田", prompt):
        names, labels = ["小麦", "面粉", "面包"], ["收割", "磨粉", "烘焙", "交付面包", "交付面粉", "升级农场"]
    elif re.search("工厂|制造", prompt):
        names, labels = ["矿石", "零件", "时钟"], ["采矿", "加工", "组装", "交付时钟", "交付零件", "升级工厂"]
    else:
        names, labels = ["咖啡豆", "浓缩", "拿铁"], ["采豆", "萃取", "加奶", "交付拿铁", "交付浓缩", "升级设备"]
    deltas = [[2,0,0], [-1,1,0], [0,-1,1], [0,0,-1], [0,-1,0], [0,0,0]]
    return dict(resources=names, hint="按订单制作，交付赚金币，升级增加收益",
                actions=[dict(label=label, delta=deltas[i], reward=[0,0,0,3,2,0][i],
                              upgrade=4 if i == 5 else 0) for i, label in enumerate(labels)])


def make_shop(task, spec, prompt, previous, feedback, rejected):
    if task["mode"] == "model":
        raw = infer(task["id"], "Fixer" if feedback else "Economy", SCHEMA,
                    dict(spec=spec.model_dump(), prompt=prompt, previous=previous,
                         feedback=feedback, rejected=rejected))
    else:
        raw = local_shop(prompt, previous)
    try:
        return Economy.model_validate(raw)
    except ValidationError as exc:
        raise PlanError(json.dumps(exc.errors(include_input=False, include_url=False,
                                              include_context=False), ensure_ascii=False)[:350]) from None
