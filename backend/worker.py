"""Single SQLite-backed task consumer. Model calls never run on request threads."""
import base64
import hashlib
import json
import logging
import threading
import tempfile
import time
from pathlib import Path

from uuid import uuid4

from .program import Program, design
from .economy import Economy, make_shop
from .orchestration import Workflow, pacing, program_role

from . import config, db, store
from .planner import MODES, WORLDS, Spec, PlanError, plan

EXAMPLES = [
    ("落日狐途", "小白狐穿越枫林，跳过岩石，在落日前坚持 30 秒。", "Kiko"),
    ("深海拾光", "驾驶潜艇，在 45 秒内收集 9 颗发光珍珠。", "Mori"),
    ("失重航线", "太空漫游，躲避波浪轨迹的陨石，生存 35 秒。", "Nova"),
    ("花田快递", "在花园里飞行，限时 40 秒收集 12 朵花蜜。", "Lulu"),
    ("霓虹超车", "驾驶赛车，高速躲避来车，坚持 35 秒。", "Rin"),
    ("极地冰点", "帮助企鹅接住从天而降的 8 颗冰晶，限时 40 秒。", "Yuki"),
]


def submit(conn, owner, prompt, asset=None, mode=None):
    mode = mode or ("model" if config.MODEL_KEY else "local")
    tid = str(uuid4())
    conn.execute(
        "INSERT INTO tasks(id,owner,prompt,asset,mode,state,step,created) VALUES(?,?,?,?,?,'pending','等待调度',?)",
        (tid, owner, prompt, asset, mode, db.now()),
    )
    return tid


def publish(conn, tid, owner):
    if not conn.execute("""SELECT 1 FROM tasks t WHERE t.id=? AND t.owner=? AND
        (t.mode='seed' OR EXISTS(SELECT 1 FROM checks WHERE task=t.id AND passed=1)
         OR NOT EXISTS(SELECT 1 FROM revisions WHERE task=t.id))""", (tid, owner)).fetchone():
        return 0
    return conn.execute(
        "UPDATE games SET published=? WHERE id=? AND owner=? AND published IS NULL",
        (db.now(), tid, owner),
    ).rowcount


def compile_level(spec: Spec, actor, seed):
    if spec.rule == "workshop":
        goal = f"{spec.seconds} 秒内完成 {spec.target} 笔订单"
    elif spec.rule in ("hunt", "catch"):
        action = "收集" if spec.rule == "hunt" else "接住"
        goal = f"{spec.seconds} 秒内{action} {spec.target} 颗星星"
    elif spec.rule in ("arena", "snake", "breakout"):
        action = {"arena": "收集星星", "snake": "吃星成长", "breakout": "击碎砖块"}[spec.rule]
        goal = f"{spec.seconds} 秒内{action}，达到 {spec.target} 分"
    else:
        goal = f"避开障碍，坚持 {spec.seconds} 秒"
    controls = {"workshop": "点击操作卡片或按数字键制作与交付", "arena": "方向键或拖动，自由移动", "snake": "方向键或滑动转向，穿墙循环，避免碰到尾巴", "jump": "空格或点击跳跃，可二段跳", "hunt": "方向键或拖动，自由移动"}
    events = []
    for i in range(spec.seconds * 3):
        digest = hashlib.sha256(f"{seed}{i}".encode()).digest()
        events.append([byte / 255 for byte in digest[:3]])
    return dict(**spec.model_dump(), goal=goal, controls=controls.get(spec.rule, "左右键或横向拖动"),
                asset=actor, seed=seed, events=events)


def material(task, log):
    prompt = task["prompt"]
    if not task["asset"]:
        log("Asset", "使用内置像素素材")
        return prompt, None, None
    asset = db.one("SELECT * FROM assets WHERE id=? AND owner=?", task["asset"], task["owner"])
    if not asset:
        raise PlanError("素材不可用")
    data = store.get(asset["key"])
    ext = asset["key"].rsplit(".", 1)[1]
    image = actor = None
    if ext == "txt":
        prompt += "\n" + data.decode("utf-8", errors="replace")[:1000]
        purpose = "创意补充"
    else:
        actor = "actor." + ext
        store.put(f"games/{task['id']}/{actor}", data)
        purpose = "动态背景" if ext == "mp4" else "玩家角色"
        if ext != "mp4" and task["mode"] == "model" and config.VISION:
            image = f"data:{store.TYPES[ext]};base64," + base64.b64encode(data).decode()
    log("Asset", f"已读取 {len(data)} 字节 · {purpose}")
    return prompt, actor, image


def conversation(tid):
    return db.rows("""WITH RECURSIVE chain(id,depth) AS (
        SELECT ?,0 UNION ALL SELECT r.parent,depth+1 FROM revisions r JOIN chain c ON c.id=r.task
        WHERE r.parent IS NOT NULL AND depth<29)
        SELECT t.id,t.prompt,g.title,g.description,r.parent,coalesce(r.turn,1) AS turn FROM chain c
        JOIN tasks t ON t.id=c.id LEFT JOIN revisions r ON r.task=c.id
        LEFT JOIN games g ON g.id=t.id ORDER BY c.depth DESC""", tid)


def candidate(game, logic):
    runtime = config.ROOT / "runtime"
    workshop = game["rule"] == "workshop"
    files = {"index.html": (runtime / ("workshop.html" if workshop else "index.html")).read_bytes(),
             "game.js": (runtime / ("workshop.js" if workshop else "game.js")).read_bytes()}
    level = json.dumps(game, ensure_ascii=False, allow_nan=False).replace("<", r"\u003c")
    files["level.js"] = ("globalThis.level=" + level).encode()
    files["logic.js"] = logic
    if game["asset"]:
        files[game["asset"]] = store.get(f"games/{game['seed']}/{game['asset']}")
    return files


def check_browser(files):
    if not config.QA_DIR:
        from .probe import probe
        return probe(files)
    with tempfile.TemporaryDirectory(dir=config.QA_DIR) as tmp:
        path = Path(tmp)
        for name, content in files.items():
            (path / name).write_bytes(content)
        (path / "ready").touch()
        result = path / "result.json"
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            if result.exists():
                return json.loads(result.read_text())
            time.sleep(.15)
    raise PlanError("试玩服务超时，请检查 QA 容器")


def bundle(game, files, log):
    prefix = "games/" + game["seed"] + "/"
    manifest = dict(protocol=1, entry="index.html", files=list(files), controls=game["controls"],
                    goal=game["goal"], hint=game["hint"],
                    sha256={name: hashlib.sha256(data).hexdigest() for name, data in files.items()})
    for name, data in files.items():
        store.put(prefix + name, data)
        if store.get(prefix + name) != data:
            raise PlanError("构建文件校验失败")
    log("Reviewer", f"已回读并校验 {len(files)} 个文件")
    key = prefix + "manifest.json"
    store.put(key, json.dumps(manifest, ensure_ascii=False).encode())
    log("Publisher", "已保存 " + key)
    return key


def execute_plan(task, spec, mission, prompt, actor, previous, prior_phases, log):
    """Fan out independent design jobs and join them before the publish gate."""
    tid = task["id"]
    flow = Workflow(tid, spec, mission, log)
    shop = spec.rule == "workshop"
    role = program_role(spec, mission, previous, prompt)
    brief = prompt + ("\n机制要求：" + mission.brief if mission.brief else "")

    def level_job(_):
        game = compile_level(spec, actor, tid)
        log("Designer", MODES[spec.rule] + " · " + game["goal"])
        return game

    def phase_job(_):
        log("Pacing", f"编排 {mission.stages} 个阶段")
        return pacing(task, spec, mission, prompt, prior_phases)

    def write(feedback="", rejected=None):
        if role == "Reuse" and not feedback:
            return (Economy if shop else Program).model_validate(previous)
        if shop:
            return make_shop(task, spec, brief, previous, feedback, rejected)
        return design(task, spec, brief, previous, feedback, rejected)

    def code_job(_):
        log(role, {"Reuse": "保留上一版程序并重新校验", "Economy": "设计资源依赖、订单和收益",
                   "Coder": "编写独立事件程序"}[role])
        program = None
        try:
            program = write()
            return program, program.compile(spec.rule), None
        except PlanError as exc:
            # The join handles all recoverable failures with one shared retry budget.
            if str(exc).startswith(("模型请求失败", "模型连接失败")):
                raise
            return program, None, exc

    def assemble(inputs):
        game = inputs["Designer"]
        if "Pacing" in inputs:
            game["phases"] = inputs["Pacing"]
        program, logic, error = inputs[role]
        feedback = ""
        for attempt in (1, 2):
            try:
                if attempt == 2:
                    log("Fixer", "根据诊断重新编写程序并复测 · " + feedback[:180])
                    program = write(feedback, program.model_dump() if program else None)
                    logic = program.compile(spec.rule)
                elif error:
                    raise error
                if shop:
                    game["economy"] = program.model_dump()
                game["hint"] = program.hint
                files = candidate(game, logic)
                detail = (f"{len(program.resources)} 种资源，{len(program.actions)} 项操作" if shop
                          else f"{len(program.rules)} 条事件规则")
                log("Builder", f"生成 logic.js · {detail} · {program.hint}")
                if task["mode"] == "seed":
                    return game, files, program
                log("Tester", f"第 {attempt} 次 Chromium 试玩 · 检查加载、输入和运行错误")
                verdict = check_browser(files)
                if not verdict["ok"]:
                    raise PlanError(verdict["report"])
            except PlanError as exc:
                feedback = str(exc)[:400]
                db.execute("INSERT INTO checks VALUES(?,?,?,?,?)", tid, attempt, 0, feedback, db.now())
                log("Reviewer", "未通过 · " + feedback)
                if feedback.startswith(("模型请求失败", "模型连接失败", "试玩服务超时", "QA 环境错误")):
                    raise
                continue
            db.execute("INSERT INTO checks VALUES(?,?,?,?,?)", tid, attempt, 1, verdict["report"], db.now())
            log("Tester", verdict["report"])
            return game, files, program
        raise PlanError("修复后仍未通过 · " + feedback)

    def save_package(inputs):
        game, files, _ = inputs["Builder"]
        return bundle(game, files, log)

    flow.add("Designer", "关卡设计", [], level_job)
    flow.add(role, {"Reuse":"复用逻辑", "Economy":"经营编程", "Coder":"事件编程"}[role], [], code_job)
    needs = ["Designer", role]
    if mission.stages > 1:
        flow.add("Pacing", "阶段编排", [], phase_job)
        needs.append("Pacing")
    flow.add("Builder", "构建校验" if task["mode"]=="seed" else "构建与试玩", needs, assemble)
    flow.add("Publisher", "保存产物", ["Builder"], save_package)
    results = flow.run()
    game, _, program = results["Builder"]
    return game, program, results["Publisher"]


def build(task):
    tid, owner = task["id"], task["owner"]

    def log(agent, detail):
        with db.connect(write=True) as conn:
            conn.execute("INSERT INTO logs VALUES(?,?,?,?)", (tid, agent, detail, db.now()))
            conn.execute("UPDATE tasks SET step=? WHERE id=?", (agent, tid))
        config.event("worker", tid, agent, detail)

    try:
        prompt, actor, image = material(task, log)
        seed = task["mode"] == "seed"
        title = next((name for name, p, _ in EXAMPLES if p == prompt), None) if seed else None
        history = conversation(tid)[:-1]
        previous = prior_program = prior_phases = None
        db.execute("DELETE FROM workflows WHERE task=?", tid)
        if history:
            row = db.one("SELECT spec FROM versions WHERE game=? ORDER BY version DESC LIMIT 1", history[-1]["id"])
            previous = json.loads(row["spec"])
            prior_program = previous.pop("program", None)
            prior_phases = previous.pop("phases", None)
            log("Memory", f"沿用第 {history[-1]['turn']} 版规格和事件程序")
            if task["asset"] and task["asset"] == db.one("SELECT asset FROM tasks WHERE id=?", history[-1]["id"])["asset"]:
                prompt = task["prompt"]
        spec, mission = plan(prompt, image, task["mode"], log, title, task=tid, previous=previous,
                             history=history[-6:], prior_stages=len(prior_phases or []) or 1)
        if previous and spec.rule != previous["rule"]:
            prior_program = prior_phases = None
        game, program, manifest = execute_plan(task, spec, mission, prompt, actor, prior_program, prior_phases, log)
        tags = MODES[spec.rule] + "," + WORLDS[spec.scene]
        saved = dict(**spec.model_dump(), program=program.model_dump())
        if game.get("phases"):
            saved["phases"] = game["phases"]
        desc = prompt if seed else game["goal"] + " · " + game["controls"]
        with db.connect(write=True) as conn:
            conn.execute("INSERT INTO games(id,owner,title,description,tags,cover) VALUES(?,?,?,?,?,?)",
                         (tid, owner, spec.title, desc, tags, spec.scene))
            conn.execute("INSERT INTO versions VALUES(?,1,?,?)", (tid, manifest, json.dumps(saved, ensure_ascii=False)))
            conn.execute("UPDATE tasks SET state='succeeded', step='可以预览', error=NULL WHERE id=?", (tid,))
            if seed:
                publish(conn, tid, owner)
    except Exception as exc:
        error = str(exc) if isinstance(exc, PlanError) else "生成失败，请检查素材及服务日志"
        log("Failed", error[:180])
        logging.error("Task %s failed: %s", tid, type(exc).__name__)
        db.execute("UPDATE tasks SET state='failed',error=? WHERE id=?", error[:180], tid)


def claim(seed_only=False):
    with db.connect(write=True) as conn:
        sql = "SELECT * FROM tasks WHERE state='pending'"
        if seed_only:
            sql += " AND mode='seed'"
        task = conn.execute(sql + " ORDER BY created,rowid LIMIT 1").fetchone()
        if task:
            conn.execute("UPDATE tasks SET state='running' WHERE id=?", (task["id"],))
        return task


class Worker:
    def __init__(self):
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True, name="builder")

    def start(self):
        db.initialize()
        with db.connect(write=True) as conn:
            conn.execute("UPDATE tasks SET state='pending' WHERE state='running'")
            for _, prompt, name in reversed(EXAMPLES):
                owner = "seed-" + name
                conn.execute("INSERT OR IGNORE INTO users(id,name) VALUES(?,?)", (owner, name))
                if not conn.execute("SELECT id FROM tasks WHERE owner=? AND state!='failed'", (owner,)).fetchone():
                    submit(conn, owner, prompt, mode="seed")
        while task := claim(seed_only=True):
            build(task)
        self.thread.start()

    def run(self):
        while not self.stop.is_set():
            try:
                task = claim()
                if task:
                    build(task)
                    continue
            except Exception:
                logging.exception("Worker queue error")
            self.wake.wait(2)
            self.wake.clear()

    def close(self):
        self.stop.set()
        self.wake.set()
        self.thread.join(timeout=3)
