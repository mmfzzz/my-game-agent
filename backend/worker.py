"""Single SQLite-backed task consumer. Model calls never run on request threads."""
import base64
import hashlib
import json
import logging
import threading
from uuid import uuid4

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
    return conn.execute(
        "UPDATE games SET published=? WHERE id=? AND owner=? AND published IS NULL",
        (db.now(), tid, owner),
    ).rowcount


def compile_level(spec: Spec, actor, seed):
    if spec.rule in ("hunt", "catch"):
        action = "收集" if spec.rule == "hunt" else "接住"
        goal = f"{spec.seconds} 秒内{action} {spec.target} 颗星星"
    else:
        goal = f"避开障碍，坚持 {spec.seconds} 秒"
    controls = {"jump": "空格或点击跳跃，可二段跳", "hunt": "方向键或拖动，自由移动"}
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
        if ext != "mp4" and task["mode"] == "model":
            image = f"data:{store.TYPES[ext]};base64," + base64.b64encode(data).decode()
    log("Asset", f"已读取 {len(data)} 字节 · {purpose}")
    return prompt, actor, image


def bundle(game, log):
    prefix = "games/" + game["seed"] + "/"
    files = {name: (config.ROOT / "runtime" / name).read_bytes() for name in ("index.html", "game.js")}
    level = json.dumps(game, ensure_ascii=False, allow_nan=False).replace("<", r"\u003c")
    files["level.js"] = ("globalThis.level=" + level).encode()
    names = list(files)
    if game["asset"]:
        names.append(game["asset"])
    manifest = dict(protocol=1, entry="index.html", files=names, controls=game["controls"], goal=game["goal"])
    log("Builder", f"编译 {len(game['events'])} 个关卡事件，打包 {len(names)} 个文件")
    for name, data in files.items():
        store.put(prefix + name, data)
    for name in names:
        data = store.get(prefix + name)
        if not data or (name in files and data != files[name]):
            raise PlanError("构建文件校验失败")
    log("Reviewer", "规则与事件范围通过，已回读全部游戏文件")
    key = prefix + "manifest.json"
    store.put(key, json.dumps(manifest, ensure_ascii=False).encode())
    log("Publisher", "已保存 " + key)
    return key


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
        spec = plan(prompt, image, task["mode"], log, title)
        game = compile_level(spec, actor, tid)
        tags = MODES[spec.rule] + "," + WORLDS[spec.scene]
        log("Designer", f"{tags} · {game['goal']} · {spec.lives} 条命")
        manifest = bundle(game, log)
        desc = prompt if seed else game["goal"] + " · " + game["controls"]
        with db.connect(write=True) as conn:
            conn.execute("INSERT INTO games(id,owner,title,description,tags,cover) VALUES(?,?,?,?,?,?)",
                         (tid, owner, spec.title, desc, tags, spec.scene))
            conn.execute("INSERT INTO versions VALUES(?,1,?,?)", (tid, manifest, spec.model_dump_json()))
            conn.execute("UPDATE tasks SET state='succeeded', step='可以预览', error=NULL WHERE id=?", (tid,))
            if seed:
                publish(conn, tid, owner)
    except Exception as exc:
        error = str(exc) if isinstance(exc, PlanError) else "生成失败，请检查素材及服务日志"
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
