"""Independent requirement extraction, contract checks and per-task evidence."""
import json
import re

from pydantic import ValidationError

from . import db
from .economy import Economy
from .inference import PlanError
from .planner import MODES, Spec, repair_local
from .program import Program, Rule

LABELS = {"title":"游戏名称", "rule":"玩法", "seconds":"时限（秒）", "target":"目标数量",
          "lives":"初始生命", "stages":"阶段数", "wave":"波浪轨迹"}
EFFECTS = {"护盾":"shield", "磁铁":"magnet", "回血":"heal", "减速":"slow", "清屏":"burst",
           "环绕障碍":"orbit", "追踪障碍":"chaser"}
MODES_TEXT = {"workshop":"经营|咖啡店|农场|合成订单|workshop", "breakout":"打砖|弹球|breakout",
              "snake":"贪吃蛇|snake", "arena":"自由挑战|竞技场|arena", "jump":"跳跃|跑酷|jump",
              "catch":"接住|接取|catch", "hunt":"收集|采集|collect", "dodge":"闪避|躲避|dodge"}


def extract(prompt):
    """Extract explicit constraints independently of what the planner proposed."""
    fields, effects = {}, []
    title = re.search(r"[《「]([^》」]+)[》」]", prompt)
    if title:
        fields["title"] = title[1].strip()
        prompt = prompt.replace(title[0], "")
    for mode, pattern in MODES_TEXT.items():
        if re.search(pattern, prompt, re.I):
            fields["rule"] = mode
            break
    phase = re.search(r"(\d+|[一二两三四])\s*个?\s*(?:阶段|关卡|波次)", prompt)
    if phase:
        fields["stages"] = int(phase[1].translate(str.maketrans("一二两三四","12234")))
        prompt = prompt.replace(phase[0],"")
    for clause in re.split(r"[,，。；;！\n]", prompt):
        timer = re.search(r"每(?:隔)?\s*(\d+)\s*秒", clause)
        bounce = re.search(r"反弹\s*(\d+)\s*次", clause)
        trigger = timer or bounce
        for name, op in EFFECTS.items():
            if name not in clause or (name == "减速" and not timer):
                continue
            off = bool(re.search(r"(?:不要|取消|移除|关闭|禁用|去掉).{0,5}"+name,clause))
            condition = dict(name=name, op=op, enabled=not off)
            if trigger and not off:
                condition["every"] = int(trigger[1])
                condition["event"] = "second" if timer else "bounce"
                length = re.search(r"(\d+)\s*秒",clause[trigger.end():])
                if length and op in ("shield","magnet","slow"):
                    condition["value"] = int(length[1])
            effects.append(condition)
        if trigger:
            clause = clause[:trigger.start()]
        clause = re.sub(r"(?:持续|冷却|第)\s*\d+\s*秒(?:的)?(?=护盾|磁铁|减速|后)", "", clause)
        duration = re.search(r"(\d+)\s*(?:秒|sec)(?!后|钟后|的?护盾|的?磁铁|的?减速)",clause,re.I)
        if duration:
            fields["seconds"] = int(duration[1])
        lives = re.search(r"(\d+)\s*(?:条命|条生命|次机会|点生命)",clause)
        if lives:
            fields["lives"] = int(lives[1])
        target = re.search(r"(\d+)\s*(?:颗|朵|枚|块|只|星|分(?!钟)|个(?!阶段|关卡|波次|技能|角色|玩家|按钮|资源)|单|份)",clause)
        if target and not re.search(r"每.{0,10}(?:加|奖励|额外|获得|收集|接住)",clause):
            fields["target"] = int(target[1])
    if "波浪" in prompt:
        fields["wave"] = not bool(re.search("不要波浪|关闭波浪|取消波浪",prompt))
    if "升级" in prompt:
        fields["upgrade"] = not bool(re.search("不要升级|关闭升级|取消升级",prompt))
    return {"explicit":fields, "effects":effects}


def display(key, value):
    if key == "rule":
        return MODES.get(value,value)
    if isinstance(value,bool):
        return "是" if value else "否"
    return str(value)


def audit(contract, game, program):
    checks = []
    for key, required in contract["fields"].items():
        if key=="upgrade":
            actual = any(a.upgrade for a in getattr(program,"actions",[]))
        elif key=="stages":
            actual = len(game.get("phases") or [None])
        else:
            actual = game[key]
        checks.append(dict(label=LABELS.get(key,"设备升级"), expected=display(key,required),
                           actual=display(key,actual), passed=actual==required))
    for item in contract["effects"]:
        matches = [r for r in getattr(program,"rules",[]) if r.do==item["op"]]
        ok = bool(matches) == item["enabled"]
        expected = "启用" if item["enabled"] else "禁用"
        if "every" in item:
            expected = f"每 {item['every']} 秒" if item["event"]=="second" else f"反弹 {item['every']} 次"
            if "value" in item:
                expected += f"持续 {item['value']} 秒"
            ok = any(r.on==item["event"] and r.every==item["every"] and r.when=="always"
                     and not r.after and not r.minScore and r.value==item.get("value",r.value) for r in matches)
        checks.append(dict(label=item["name"], expected=expected, passed=ok,
                           actual=expected if ok else "条件不符" if matches else "未生成"))
    return checks


class RequirementAgent:
    def __init__(self, tid, prompt, log):
        self.tid, self.log = tid, log
        self.doc = dict(**extract(prompt), fields={}, adjustments=[], attempts=[], status="planning")
        self.save()
        log("Requirement", f"提取 {len(self.doc['explicit'])+len(self.doc['effects'])} 项显式要求")

    def save(self):
        db.execute("""INSERT INTO evaluations VALUES(?,?) ON CONFLICT(task)
                    DO UPDATE SET document=excluded.document""",self.tid,json.dumps(self.doc,ensure_ascii=False))

    def align(self, spec, mission):
        original = spec.model_dump()
        values = dict(original)
        requested = self.doc["explicit"]
        for key in values.keys() & requested.keys():
            values[key] = requested[key]
        if "stages" in requested:
            mission.stages = requested["stages"]
        if not 1 <= mission.stages <= 4:
            raise PlanError("仅支持 1 到 4 个阶段")
        try:
            fixed = Spec.model_validate(repair_local(values))
        except ValidationError:
            raise PlanError("显式要求超出游戏引擎支持的范围") from None
        fields = dict(rule=fixed.rule, title=fixed.title, seconds=fixed.seconds, stages=mission.stages)
        if fixed.rule != "workshop":
            fields["lives"] = fixed.lives
        if fixed.rule not in ("jump","dodge"):
            fields["target"] = fixed.target
        if "wave" in requested:
            if requested["wave"] and fixed.rule not in ("hunt", "arena", "catch", "dodge"):
                raise PlanError("该玩法没有可应用波浪轨迹的物体")
            fields["wave"] = fixed.wave
        if "target" in requested and "target" not in fields:
            self.doc["adjustments"].append("范围调整 · 生存玩法以坚持到时限为目标，不使用计分目标")
        if "lives" in requested and "lives" not in fields:
            self.doc["adjustments"].append("范围调整 · 经营玩法不使用生命值")
        if "upgrade" in requested and fixed.rule=="workshop":
            fields["upgrade"] = requested["upgrade"]
        self.doc["fields"] = fields
        for key, value in fields.items():
            if key not in original:
                continue
            before = requested.get(key,original[key])
            if before != value or original[key]!=value:
                prefix = "范围调整" if before!=value else "纠正规划"
                change = f"{prefix} · {LABELS[key]} {display(key,before if before!=value else original[key])} → {display(key,value)}"
                self.doc["adjustments"].append(change)
                self.log("Requirement", change)
        self.doc["status"] = "testing"
        self.save()
        return fixed

    def record(self, number, category, report, checks, metrics, action):
        self.doc["attempts"].append(dict(number=number,category=category,report=report,
                                         checks=checks,metrics=metrics,action=action))
        self.doc["status"] = "passed" if category=="pass" else "repairing" if action else "failed"
        self.save()

    def fail(self, error):
        self.doc.update(status="failed", error=error)
        self.save()


def fix_effects(program, contract):
    if isinstance(program, Economy) and contract["fields"].get("upgrade") is False:
        return Economy(resources=program.resources, actions=[a for a in program.actions if not a.upgrade],
                       hint="按订单制作，交付赚取金币")
    if not isinstance(program,Program):
        return program
    if not contract["effects"]:
        return program
    rules = list(program.rules)
    hints = []
    for item in contract["effects"]:
        op = item["op"]
        if not item["enabled"] or "every" in item:
            rules = [r for r in rules if r.do!=op]
        if not item["enabled"]:
            continue
        if not any(r.do==op for r in rules):
            period, value = item.get("every",6), item.get("value",2)
            if not 1<=period<=15 or not 1<=value<=5:
                raise PlanError("机制周期须在 1..15 秒内，持续时间须在 1..5 秒内")
            rules.append(Rule(on=item.get("event","second"),every=period,when="always",do=op,value=value))
            prefix = f"反弹{period}次" if item.get("event")=="bounce" else f"每{period}秒"
            hints.append(prefix + "触发" + item["name"])
    if not rules:
        raise PlanError("需保留一项有效事件，请更换机制")
    if len(rules)>16:
        raise PlanError("事件数量超过 16 条")
    return Program(hint=" · ".join(hints)[:40] or "按目标完成挑战",rules=rules)
