"""Project history and immutable, queued edits built from a pinned game package."""
import hashlib
import json
from uuid import uuid4

from fastapi import HTTPException
from pydantic import ValidationError

from . import db, media, store, worker
from .economy import Economy
from .inference import PlanError
from .planner import MODES, WORLDS, Mission, Spec
from .program import Program
from .quality import audit


def next_turn(conn, root):
    # A fork from an older version also gets a new number, not its sibling's number.
    return conn.execute("""SELECT max(coalesce(max(turn),1),count(*)) + 1
                           FROM revisions WHERE root=?""", (root,)).fetchone()[0]


def source(conn, tid, owner, remix=False):
    row = conn.execute("""SELECT t.id,t.owner,t.asset,t.mode,g.published,g.title,u.name AS author,
        coalesce(r.root,t.id) root,v.version,v.spec,v.manifest,coalesce(p.enabled,0) enabled
        FROM tasks t JOIN games g ON g.id=t.id JOIN users u ON u.id=t.owner
        JOIN versions v ON v.game=t.id LEFT JOIN revisions r ON r.task=t.id
        LEFT JOIN remix_permissions p ON p.game=t.id
        WHERE t.id=? AND t.state='succeeded' ORDER BY v.version DESC LIMIT 1""",(tid,)).fetchone()
    if not row or (row["owner"]!=owner and not (
            remix and row["published"] and (row["mode"]=="seed" or row["enabled"]))):
        raise HTTPException(404,"找不到作品或作者未开放 Remix")
    return row


def provenance(tid):
    return db.one("""SELECT g.title,u.name AS author,
        CASE WHEN g.published IS NOT NULL THEN g.id END AS id
        FROM revisions r JOIN studio_ops o ON o.task=r.root AND o.kind='remix'
        JOIN games g ON g.id=o.source JOIN users u ON u.id=g.owner WHERE r.task=?""",tid)


def access(game, viewer):
    flag = db.one("""SELECT (t.mode='seed' OR coalesce(p.enabled,0)) enabled FROM tasks t
                     LEFT JOIN remix_permissions p ON p.game=t.id WHERE t.id=?""",game["id"])
    game["remixable"] = bool(game["owner"]==viewer or game["published"] and flag["enabled"])
    game["origin"] = provenance(game["id"])


def projects(owner):
    rows = db.rows("""WITH items AS (
        SELECT t.id,coalesce(r.root,t.id) root,t.created,t.state,t.prompt,g.title,g.cover,g.tags,
        g.published,coalesce(g.plays,0) plays,t.rowid seq
        FROM tasks t LEFT JOIN revisions r ON r.task=t.id LEFT JOIN games g ON g.id=t.id
        WHERE t.owner=?
    ), ranked AS (
        SELECT *,row_number() OVER(PARTITION BY root ORDER BY seq DESC) pos,
        count(*) OVER(PARTITION BY root) total,
        sum(plays) OVER(PARTITION BY root) visits,
        sum(published IS NOT NULL) OVER(PARTITION BY root) live,
        sum(state='succeeded' AND published IS NULL) OVER(PARTITION BY root) drafts,
        sum(state IN ('pending','running')) OVER(PARTITION BY root) busy,
        first_value(id) OVER(PARTITION BY root ORDER BY published IS NULL,seq DESC) release_id,
        first_value(id) OVER(PARTITION BY root ORDER BY (state='succeeded' AND published IS NULL) DESC,seq DESC) draft_id,
        first_value(title) OVER(PARTITION BY root ORDER BY title IS NULL,seq DESC) last_title,
        first_value(cover) OVER(PARTITION BY root ORDER BY title IS NULL,seq DESC) last_cover
        FROM items
    ) SELECT i.id,i.root,i.created,i.state,i.total,i.live,i.drafts,i.busy,i.visits,i.published,
      d.id draft_id,d.title draft_title,d.cover draft_cover,d.created draft_time,
      l.id release_id,l.title release_title,l.cover release_cover,l.created release_time,
      coalesce(i.last_title,substr(i.prompt,1,60)) title,coalesce(i.last_cover,2) cover,
      coalesce(p.archived,0) archived, o.kind='remix' remix
      FROM ranked i
      LEFT JOIN items d ON d.id=i.draft_id AND i.drafts>0
      LEFT JOIN items l ON l.id=i.release_id AND i.live>0
      LEFT JOIN project_settings p ON p.root=i.root
      LEFT JOIN studio_ops o ON o.task=i.root WHERE i.pos=1 ORDER BY i.seq DESC""",owner)
    notes = db.rows("SELECT id,prompt,updated,revision FROM studio_notes WHERE owner=? ORDER BY updated DESC",owner)
    return dict(projects=rows,notes=notes)


def detail(owner, tid):
    task = db.one("""SELECT t.id,t.error,t.step,coalesce(r.root,t.id) root,coalesce(p.archived,0) archived
                     FROM tasks t LEFT JOIN revisions r ON r.task=t.id
                     LEFT JOIN project_settings p ON p.root=coalesce(r.root,t.id)
                     WHERE t.id=? AND t.owner=?""",tid,owner)
    if not task:
        raise HTTPException(404,"找不到作品")
    versions = db.rows("""SELECT t.id,t.created,t.prompt,t.state,g.published,g.title,g.tags,g.plays,
        r.parent,coalesce(o.kind,'create') kind,coalesce(p.enabled,0) sharing,
        (SELECT count(*) FROM game_reactions x WHERE x.game=t.id AND kind='like') likes,
        (SELECT count(*) FROM game_comments x WHERE x.game=t.id) comments
        FROM tasks t LEFT JOIN revisions r ON r.task=t.id LEFT JOIN games g ON g.id=t.id
        LEFT JOIN studio_ops o ON o.task=t.id LEFT JOIN remix_permissions p ON p.game=t.id
        WHERE t.owner=? AND coalesce(r.root,t.id)=? ORDER BY t.rowid""",owner,task["root"])
    for index,row in enumerate(versions,1):
        row["number"] = index
    task.update(versions=versions,origin=provenance(tid),spec=None)
    build = db.one("SELECT * FROM versions WHERE game=? ORDER BY version DESC LIMIT 1",tid)
    if build:
        spec = json.loads(build["spec"])
        task.update(spec=spec,build=build["version"],worlds=WORLDS,mode=MODES[spec["rule"]])
        manifest = json.loads(store.get(build["manifest"]))
        task["media"] = {k:v for k,v in manifest.get("sha256",{}).items()
                         if k.startswith(("actor.","background."))}
    return task


def settings(owner,tid,body):
    action,value = body.get("action"),body.get("value")
    if type(value) is not bool:
        raise HTTPException(400,"请指定开关状态")
    with db.connect(write=True) as conn:
        if action=="archive":
            row = conn.execute("""SELECT coalesce(r.root,t.id) root FROM tasks t
                LEFT JOIN revisions r ON r.task=t.id WHERE t.id=? AND t.owner=?""",(tid,owner)).fetchone()
            if not row:
                raise HTTPException(404,"找不到作品")
            conn.execute("INSERT OR REPLACE INTO project_settings VALUES(?,?)",(row["root"],value))
        elif action=="share":
            source(conn,tid,owner)
            conn.execute("INSERT OR REPLACE INTO remix_permissions VALUES(?,?)",(tid,value))
        elif action=="publish":
            source(conn,tid,owner)
            changed = worker.publish(conn,tid,owner) if value else conn.execute(
                "UPDATE games SET published=NULL WHERE id=? AND owner=? AND published IS NOT NULL",
                (tid,owner)).rowcount
            if not changed:
                raise HTTPException(409,"状态已变化或未通过验收，请刷新")
        else:
            raise HTTPException(400,"不支持该操作")
    return {"ok":True}


def parameters(snapshot,changes):
    original = {k:snapshot[k] for k in Spec.model_fields}
    rule = original["rule"]
    allowed = {"title","seconds","scene"}
    if rule!="workshop":
        allowed.update(("lives","speed","color"))
    if rule not in ("jump","dodge"):
        allowed.add("target")
    if rule in ("catch","hunt","arena","dodge"):
        allowed.add("wave")
    if not isinstance(changes,dict) or set(changes)-allowed:
        raise PlanError("存在不可编辑的参数")
    try:
        spec = Spec.model_validate({**original,**changes})
    except ValidationError as exc:
        first = exc.errors(include_input=False)[0]
        raise PlanError("请检查时限与目标密度" if not first["loc"] else
                        "参数超出允许范围 · "+str(first["loc"][0])) from None
    shop = rule=="workshop"
    program = (Economy if shop else Program).model_validate(snapshot["program"])
    if not shop and any(r.after>=spec.seconds or r.minScore>=spec.target for r in program.rules):
        raise PlanError("新时限或目标会导致已有事件无法触发")
    return spec,program


def enqueue(owner,tid,body):
    kind = body.get("kind")
    if kind not in ("edit","restore","remix"):
        raise HTTPException(400,"不支持的版本操作")
    with db.connect(write=True) as conn:
        row = source(conn,tid,owner,kind=="remix")
        if "build" in body and (type(body["build"]) is not int or row["version"]!=body["build"]):
            raise HTTPException(409,"源版本已重新构建，请刷新")
        if conn.execute("""SELECT count(*) FROM tasks WHERE owner=? AND state IN ('pending','running')""",
                        (owner,)).fetchone()[0]>=3:
            raise HTTPException(429,"请等待现有任务完成")
        data = json.loads(row["spec"])
        changes = body.get("changes",{})
        if kind!="edit" and changes:
            raise HTTPException(400,"只有编辑操作能修改参数")
        if kind=="remix":
            changes = {"title":data["title"][:16]+" · Remix"}
        try:
            spec,_ = parameters(data,changes)
        except PlanError as exc:
            raise HTTPException(400,str(exc)) from None
        if kind=="edit" and all(data[k]==v for k,v in spec.model_dump().items()):
            raise HTTPException(400,"请先修改至少一个参数")
        action = {"edit":"调整参数","restore":"恢复历史版本","remix":"Remix"}[kind]
        parent = None if kind=="remix" else tid
        new = worker.submit(conn,owner,action+" · "+row["title"],row["asset"] if parent else None,mode="studio")
        root = row["root"] if parent else new
        turn = next_turn(conn,root) if parent else 1
        conn.execute("INSERT INTO revisions VALUES(?,?,?,?)",(new,parent,root,turn))
        conn.execute("INSERT INTO studio_ops VALUES(?,?,?,?,?)",
                     (new,kind,tid,row["version"],json.dumps(changes,ensure_ascii=False)))
        if parent:
            conn.execute("UPDATE project_settings SET archived=0 WHERE root=?",(root,))
    return {"id":new}


def read_package(key):
    manifest = json.loads(store.get(key))
    prefix = key.rsplit("/",1)[0]+"/"
    files = {}
    for name in manifest["files"]:
        raw = store.get(prefix+name)
        if hashlib.sha256(raw).hexdigest()!=manifest["sha256"].get(name):
            raise PlanError("原作品文件校验失败")
        files[name] = raw
    return files


def copy_art(task,op,files):
    # Cross-account copies use only the visible, already packaged files. No TXT,
    # reference sheets, private IDs, original uploads or conversation cross over.
    doc = media.document(op["source"]) if op["kind"]!="remix" else None
    if not doc:
        slots = dict.fromkeys(media.SLOTS,"")
        items = {}
        for name,raw in files.items():
            if not name.startswith(("actor.","background.")):
                continue
            role,ext = name.split(".")
            if ext=="mp4":
                role = "background"
            item = media.save(task["owner"],raw,ext,"作品"+("角色" if role=="actor" else "背景"),"studio")
            slots[role] = item["id"]
            items[role] = item
        if not items:
            return
        doc = dict(slots=slots,items=items)
    doc.update(vision=False,sent=False)
    db.execute("INSERT OR REPLACE INTO artwork VALUES(?,?)",task["id"],json.dumps(doc,ensure_ascii=False))


def build_variant(task,review,log):
    tid = task["id"]
    op = db.one("""SELECT o.*,v.spec,v.manifest FROM studio_ops o JOIN versions v
                ON v.game=o.source AND v.version=o.build WHERE o.task=?""",tid)
    snapshot = json.loads(op["spec"])
    spec,program = parameters(snapshot,json.loads(op["changes"]))
    log("Studio","核对原版本清单与游戏规则")
    files = read_package(op["manifest"])
    level = json.loads(files["level.js"].removeprefix(b"globalThis.level="))
    if op["kind"]!="restore":
        game = worker.compile_level(spec,level.get("asset"),tid)
        # Keep identical scenery, spawn order and recipes for existing time steps.
        count = min(len(game["events"]),len(level["events"]))
        game["events"][:count] = level["events"][:count]
        for key in ("background","phases","economy","hint"):
            if key in level:
                game[key] = level[key]
        files = worker.candidate(game,program.compile(spec.rule),files)
        level = game
    original = db.one("SELECT document FROM evaluations WHERE task=?",op["source"])
    if original and op["kind"]!="remix":
        # Carry mechanism tests forward without importing private prompt/analysis.
        review.doc["effects"] = json.loads(original["document"]).get("effects",[])
    review.align(spec,Mission(stages=len(snapshot.get("phases") or [None])))
    checks = audit(review.doc,level,program)
    if not all(c["passed"] for c in checks):
        raise PlanError("版本与参数不符")
    log("Tester","独立试玩新草稿，保留选定参数")
    verdict = worker.check_browser(files,review.doc["effects"])
    metrics = verdict.get("metrics",{})
    if verdict["ok"]:
        worker.verify_metrics(metrics,review.doc["effects"])
    db.execute("INSERT INTO checks VALUES(?,?,?,?,?)",tid,1,int(verdict["ok"]),verdict["report"],db.now())
    review.record(1,"pass" if verdict["ok"] else "runtime",verdict["report"],checks,metrics,"")
    if not verdict["ok"]:
        raise PlanError(verdict["report"])
    copy_art(task,op,files)
    # A restore retains byte-identical files, including the original in-game seed.
    key = worker.bundle(dict(level,seed=tid),files,log)
    return spec,level,program,key


def note(owner,nid):
    row = db.one("SELECT * FROM studio_notes WHERE id=? AND owner=?",nid,owner)
    if not row:
        raise HTTPException(404,"找不到创意草稿")
    row["art"] = json.loads(row["art"])
    row["art"]["items"] = {k:media.find(v,owner) for k,v in row["art"]["slots"].items()
                           if v and v!="generate"}
    return row


def save_note(owner,body):
    nid = body.get("id")
    prompt = body.get("prompt")
    parent,asset = body.get("parent"),body.get("asset")
    if not isinstance(prompt,str) or not 1<=len(prompt.strip())<=1000:
        raise HTTPException(400,"请填写 1 至 1000 字的创意")
    if any(x is not None and not isinstance(x,str) for x in (nid,parent,asset)):
        raise HTTPException(400,"草稿参数不正确")
    with db.connect(write=True) as conn:
        if parent is not None:
            source(conn,parent,owner)
        if asset is not None and not conn.execute(
                "SELECT 1 FROM assets WHERE id=? AND owner=? AND key LIKE '%.txt'",(asset,owner)).fetchone():
            raise HTTPException(400,"文字素材不可用")
        try:
            doc = media.options(conn,owner,dict(art=body.get("art",{})),None,None)
        except PlanError as exc:
            raise HTTPException(400,str(exc)) from None
        doc["vision"] = False
        fields = (prompt.strip(),parent,asset,json.dumps(doc),db.now())
        if nid is None:
            nid = str(uuid4())
            conn.execute("INSERT INTO studio_notes VALUES(?,?,?,?,?,?,?,1)",(nid,owner,*fields))
            revision = 1
        else:
            revision = body.get("revision")
            if type(revision) is not int or not conn.execute("""UPDATE studio_notes SET
                prompt=?,parent=?,asset=?,art=?,updated=?,revision=revision+1
                WHERE id=? AND owner=? AND revision=?""",(*fields,nid,owner,revision)).rowcount:
                raise HTTPException(409,"草稿已变化，请重新打开后再编辑")
            revision += 1
    return dict(id=nid,revision=revision)
