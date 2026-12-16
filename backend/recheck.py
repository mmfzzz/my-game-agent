"""Recompile saved gameplay after compiler fixes, keeping immutable prior packages."""
import argparse
import json
from uuid import uuid4

from . import config, db, store, worker
from .quality import audit
from .planner import Spec
from .economy import Economy
from .program import Program, enforce_timers


def recheck(tid):
    row = db.one("""SELECT t.prompt,v.version,v.spec,v.manifest FROM tasks t JOIN versions v ON t.id=v.game
                    WHERE t.id=? AND t.state='succeeded' ORDER BY v.version DESC LIMIT 1""", tid)
    if not row:
        raise ValueError("未找到成功的生成记录")
    data = json.loads(row["spec"])
    raw = data.pop("program")
    phases = data.pop("phases", None)
    program = (Economy.model_validate(raw) if data["rule"] == "workshop" else
               enforce_timers(Program.model_validate(raw), row["prompt"]))
    spec = Spec.model_validate(data)
    old = row["manifest"].rsplit("/", 1)[0]
    names = json.loads(store.get(row["manifest"]))["files"]
    asset = next((name for name in names if name.startswith("actor.")),None)
    background = next((name for name in names if name.startswith("background.")),None)
    level = worker.compile_level(spec, asset, tid)
    level.update(seed=str(uuid4()), hint=program.hint)
    if phases:
        level["phases"] = data["phases"] = phases
    if spec.rule == "workshop":
        level["economy"] = program.model_dump()
    if background:
        level["background"] = background
    for name in (asset,background):
        if name:
            store.put("games/" + level["seed"] + "/" + name, store.get(old + "/" + name))
    files = worker.candidate(level, program.compile(spec.rule))
    evaluation = db.one("SELECT document FROM evaluations WHERE task=?", tid)
    doc = json.loads(evaluation["document"]) if evaluation else None
    effects = doc["effects"] if doc else []
    checks = audit(doc, level, program) if doc else []
    if not all(c["passed"] for c in checks):
        raise RuntimeError("新版本与原始验收要求不一致")
    verdict = worker.check_browser(files, effects)
    if not verdict["ok"]:
        raise RuntimeError(verdict["report"])
    worker.verify_metrics(verdict["metrics"], effects)
    key = worker.bundle(level, files, lambda *args: config.event("recheck", tid, *args))
    with db.connect(write=True) as conn:
        conn.execute("INSERT INTO versions VALUES(?,?,?,?)", (tid, row["version"] + 1, key,
                     json.dumps(dict(**data, program=program.model_dump()), ensure_ascii=False)))
        if doc:
            doc["attempts"].append(dict(number=len(doc["attempts"])+1, category="pass",
                report="重新构建 · "+verdict["report"], checks=checks, metrics=verdict["metrics"], action=""))
            conn.execute("UPDATE evaluations SET document=? WHERE task=?", (json.dumps(doc, ensure_ascii=False), tid))
        conn.execute("INSERT INTO logs VALUES(?,?,?,?)", (tid, "Recheck", program.hint + " · " + verdict["report"], db.now()))
    print(key, program.hint, verdict["report"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("task")
    recheck(parser.parse_args().task)
