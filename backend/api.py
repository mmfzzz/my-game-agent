"""PixelPort HTTP API and browser shell."""
import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
import time
from urllib.parse import unquote
from collections import Counter
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as HTTPError

from . import community, config, db, media, store, worker, studio, social
from .inference import PlanError

GAMES = """SELECT g.*,u.name author,v.manifest FROM games g
           JOIN users u ON g.owner=u.id JOIN versions v ON v.game=g.id AND v.version=(SELECT MAX(version) FROM versions WHERE game=g.id)"""
SESSION_TTL = 7 * 86400
attempts = Counter()
limit_lock = threading.Lock()
window = time.monotonic()


@asynccontextmanager
async def lifespan(app):
    app.state.worker = worker.Worker()
    app.state.worker.start()
    try:
        yield
    finally:
        app.state.worker.close()


app = FastAPI(lifespan=lifespan, openapi_url=None)


@app.exception_handler(HTTPError)
async def http_error(request, exc):
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


@app.exception_handler(Exception)
async def unexpected(request, exc):
    logging.error("Request failed: %s", type(exc).__name__)
    return JSONResponse({"error": "服务异常，请稍后重试"}, status_code=500)


@app.middleware("http")
async def guard(request: Request, call_next):
    host = request.headers.get("host", "")
    if not re.fullmatch(r"(localhost|127\.0\.0\.1)(:\d+)?", host):
        return JSONResponse({"error": "仅允许本机访问"}, status_code=403)
    if request.method == "POST":
        if (request.headers.get("x-orbit") != "1" or
                request.headers.get("origin") not in (None, "http://" + host)):
            return JSONResponse({"error": "来源无效"}, status_code=403)
    api = request.url.path.startswith("/api/")
    config.event("api" if api else "web", request.method, request.url.path)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    if api:
        response.headers["Cache-Control"] = "no-store"
    return response


async def read_body(request, maximum):
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > maximum:
            raise HTTPException(413, "文件或请求过大")
        data.extend(chunk)
    return bytes(data)


async def payload(request: Request):
    try:
        body = json.loads(await read_body(request, 16384))
        if isinstance(body, dict):
            return body
    except (ValueError, RecursionError):
        pass
    raise HTTPException(400, "数据格式错误")


def token(request):
    return hashlib.sha256(request.cookies.get("orbit", "").encode()).hexdigest()


def current(request: Request):
    return db.one("""SELECT u.id,u.name FROM users u JOIN sessions s ON s.owner=u.id
                     WHERE s.id=? AND s.expires>?""", token(request), db.now())


def authenticated(user=Depends(current)):
    if not user:
        raise HTTPException(401, "请先登录")
    return user["id"]


def password_hash(password, salt):
    # Keep the byte representation and scrypt defaults of the original account records.
    return hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1, dklen=64).hex()


def throttle(email):
    global window
    with limit_lock:
        if time.monotonic() - window >= 60:
            attempts.clear()
            window = time.monotonic()
        attempts[email] += 1
        if attempts[email] > 15:
            raise HTTPException(429, "尝试过多，请稍后再试")


@app.get("/api/me")
def me(user=Depends(current)):
    return dict(user=user, mode="model" if config.MODEL_KEY else "local", origin=config.ORIGIN, vision=config.VISION, model=config.MODEL_NAME if config.MODEL_KEY else None)


@app.post("/api/login")
@app.post("/api/register")
def login(request: Request, response: Response, body=Depends(payload)):
    email, password = body.get("email"), body.get("password")
    if not isinstance(email, str) or len(email) > 180 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email.strip()):
        raise HTTPException(400, "请输入正确的邮箱")
    email = email.strip().lower()
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        raise HTTPException(400, "密码长度为 8 至 128 位")
    throttle(email)
    if request.url.path == "/api/register":
        owner, salt = str(uuid4()), str(uuid4())
        stored = salt + ":" + password_hash(password, salt)
        if not db.execute("INSERT OR IGNORE INTO users VALUES(?,?,?,?)", owner, email, email.split("@")[0][:16], stored):
            raise HTTPException(409, "邮箱已注册")
    else:
        user = db.one("SELECT id,password FROM users WHERE email=?", email)
        salt, _, expected = (user["password"] if user else "missing:").partition(":")
        if not hmac.compare_digest(password_hash(password, salt), expected) or not user:
            raise HTTPException(401, "邮箱或密码错误")
        owner = user["id"]
    session = secrets.token_hex(32)
    with db.connect(write=True) as conn:
        conn.execute("DELETE FROM sessions WHERE expires<? OR id=?", (db.now(), token(request)))
        conn.execute("INSERT INTO sessions VALUES(?,?,?)",
                     (hashlib.sha256(session.encode()).hexdigest(), owner, db.now() + SESSION_TTL * 1000))
    response.set_cookie("orbit", session, path="/api", max_age=SESSION_TTL, httponly=True, samesite="lax")
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request, response: Response, owner=Depends(authenticated)):
    db.execute("DELETE FROM sessions WHERE id=? AND owner=?", token(request), owner)
    response.delete_cookie("orbit", path="/api")
    return {"ok": True}


def extension(data, content_type):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    if data[4:8] == b"ftyp" and re.search(b"isom|iso2|mp4|avc1", data[8:32]):
        return "mp4"
    if content_type == "text/plain" and 0 < len(data) <= 4096 and b"\x00" not in data:
        return "txt"
    raise HTTPException(400, "仅支持 PNG、JPG、WebP、MP4 和 4KB 内的 TXT")


async def upload_bytes(request: Request):
    return await read_body(request, 5 * 1024 * 1024)


@app.post("/api/assets")
def upload(request: Request, owner=Depends(authenticated), data=Depends(upload_bytes)):
    ext = extension(data, request.headers.get("content-type", "").split(";")[0])
    label = unquote(request.headers.get("x-filename",""))[:48] or "上传素材."+ext
    try:
        return media.save(owner,data,ext,label)
    except PlanError as exc:
        raise HTTPException(400,str(exc)) from None


@app.get("/api/assets")
def library(before: int = 0, owner=Depends(authenticated)):
    rows = db.rows("""SELECT a.id,v.rowid AS cursor,v.info FROM visual_assets v JOIN assets a ON v.asset=a.id
                      WHERE a.owner=? AND (?=0 OR v.rowid<?) ORDER BY v.rowid DESC LIMIT 24""",owner,before,before)
    return [dict(id=r["id"],cursor=r["cursor"],**json.loads(r["info"])) for r in rows]


@app.get("/api/assets/{aid}/preview")
def preview(aid: str, owner=Depends(authenticated)):
    try:
        media.find(aid,owner)
    except PlanError:
        raise HTTPException(404,"素材不可用") from None
    return Response(store.get(f"uploads/{aid}/preview.png"),media_type="image/png")


@app.get("/api/creators/{uid}")
def creator(uid: str, tab: str = "works", offset: int = 0, user=Depends(current)):
    return social.profile(uid, user["id"] if user else "", tab, offset)


@app.post("/api/profile")
def edit_profile(owner=Depends(authenticated), body=Depends(payload)):
    return social.edit(owner, body)


@app.post("/api/creators/{uid}/follow")
def follow(uid: str, owner=Depends(authenticated), body=Depends(payload)):
    return social.follow(uid, owner, body)


@app.get("/api/rankings")
def rankings(sort: str = "hot", mode: str = "", offset: int = 0):
    return social.rankings(sort, mode, offset)


@app.get("/api/games/{gid}/detail")
def detail(gid: str, user=Depends(current)):
    return social.detail(gid, user["id"] if user else "")


@app.get("/api/games")
def games(user=Depends(current)):
    return community.feed(GAMES, user["id"] if user else "")


@app.post("/api/games/{gid}/reaction")
def reaction(gid: str, owner=Depends(authenticated), body=Depends(payload)):
    return community.react(gid, owner, body)


@app.get("/api/games/{gid}/comments")
def comments(gid: str, before: int | None = None, user=Depends(current)):
    return community.comments(gid, user["id"] if user else "", before)


@app.post("/api/games/{gid}/comments")
def comment(gid: str, owner=Depends(authenticated), body=Depends(payload)):
    return community.add_comment(gid, owner, body)


@app.post("/api/games/{gid}/comments/{cid}/delete")
def delete_comment(gid: str, cid: int, owner=Depends(authenticated)):
    return community.remove_comment(gid, owner, cid)


@app.get("/api/games/{gid}")
@app.post("/api/games/{gid}/play")
def game(request: Request, gid: str, user=Depends(current)):
    result = db.one(GAMES + " WHERE g.id=? AND (published IS NOT NULL OR g.owner=?)",
                    gid, user["id"] if user else "")
    if not result:
        raise HTTPException(404, "游戏不存在或尚未发布")
    studio.access(result,user["id"] if user else None)
    if request.method == "POST" and result["published"]:
        community.record_play(gid, user["id"] if user else "")
    return result


@app.post("/api/games/{gid}/publish")
def publish(gid: str, owner=Depends(authenticated)):
    with db.connect(write=True) as conn:
        if not worker.publish(conn, gid, owner):
            raise HTTPException(409, "无法发布，请确认归属和发布状态")
    return {"id": gid}


@app.get("/api/studio")
def projects(owner=Depends(authenticated)):
    return studio.projects(owner)


@app.get("/api/studio/{tid}")
def project(tid: str, owner=Depends(authenticated)):
    return studio.detail(owner,tid)


@app.post("/api/studio/{tid}/settings")
def project_settings(tid: str, owner=Depends(authenticated), body=Depends(payload)):
    return studio.settings(owner,tid,body)


@app.post("/api/studio/{tid}/versions")
def version(request: Request, tid: str, owner=Depends(authenticated), body=Depends(payload)):
    result = studio.enqueue(owner,tid,body)
    request.app.state.worker.wake.set()
    return result


@app.post("/api/notes")
def save_note(owner=Depends(authenticated),body=Depends(payload)):
    return studio.save_note(owner,body)


@app.get("/api/notes/{nid}")
def get_note(nid: str,owner=Depends(authenticated)):
    return studio.note(owner,nid)


@app.post("/api/notes/{nid}/delete")
def delete_note(nid: str,owner=Depends(authenticated),body=Depends(payload)):
    rev = body.get("revision")
    if type(rev) is not int or not db.execute(
        "DELETE FROM studio_notes WHERE id=? AND owner=? AND revision=?",nid,owner,rev):
        raise HTTPException(409,"草稿已变化，请刷新")
    return {"ok":True}


@app.post("/api/tasks")
def create(request: Request, owner=Depends(authenticated), body=Depends(payload)):
    prompt, asset = body.get("prompt"), body.get("asset") or None
    if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 1000:
        raise HTTPException(400, "创意需为 1 至 1000 字")
    with db.connect(write=True) as conn:
        if asset and (not isinstance(asset, str) or not conn.execute(
                "SELECT id FROM assets WHERE owner=? AND id=?", (owner, asset)).fetchone()):
            raise HTTPException(400, "素材不可用")
        count = conn.execute("SELECT count(*) FROM tasks WHERE owner=? AND state IN ('running','pending')",
                             (owner,)).fetchone()[0]
        if count >= 3:
            raise HTTPException(429, "请等待现有任务完成")
        parent = body.get("parent")
        if parent is not None:
            if not isinstance(parent, str):
                raise HTTPException(400, "版本无效")
            prev = conn.execute("""SELECT t.asset,coalesce(r.root,t.id) AS root,coalesce(r.turn,1) AS turn
                                FROM tasks t LEFT JOIN revisions r ON t.id=r.task
                                WHERE t.id=? AND t.owner=? AND t.state='succeeded'""", (parent, owner)).fetchone()
            if not prev:
                raise HTTPException(404, "找不到可编辑版本")
            if "asset" not in body:
                asset = prev["asset"]
        try:
            art = media.options(conn,owner,body,parent,asset)
        except PlanError as exc:
            raise HTTPException(400,str(exc)) from None
        # Legacy API clients pass one image or video as asset. In V2.3 the
        # visual slots are authoritative, and only TXT belongs in tasks.asset.
        if asset and not conn.execute("SELECT key FROM assets WHERE id=?",(asset,)).fetchone()["key"].endswith(".txt"):
            asset = None
        tid = worker.submit(conn, owner, prompt.strip(), asset)
        if any(art["slots"].values()):
            conn.execute("INSERT INTO artwork VALUES(?,?)",(tid,json.dumps(art)))
        conn.execute("INSERT INTO revisions VALUES(?,?,?,?)",
                     (tid, parent, prev["root"] if parent else tid, studio.next_turn(conn,prev["root"]) if parent else 1))
        if parent:
            conn.execute("UPDATE project_settings SET archived=0 WHERE root=?",(prev["root"],))
    request.app.state.worker.wake.set()
    return {"id": tid}


@app.get("/api/tasks")
def history(owner=Depends(authenticated)):
    return db.rows("""SELECT t.*,g.title,g.published,r.turn FROM tasks t LEFT JOIN games g ON t.id=g.id LEFT JOIN revisions r ON t.id=r.task
                      WHERE t.owner=? AND NOT EXISTS(SELECT 1 FROM project_settings p
                         WHERE p.root=coalesce(r.root,t.id) AND p.archived=1)
                      ORDER BY t.created DESC,t.rowid DESC LIMIT 30""", owner)


@app.get("/api/tasks/{tid}")
def task(tid: str, owner=Depends(authenticated)):
    result = db.one("""SELECT t.*,g.published,v.manifest FROM tasks t LEFT JOIN games g ON t.id=g.id
                       LEFT JOIN versions v ON v.game=t.id AND v.version=(SELECT MAX(version) FROM versions WHERE game=g.id) WHERE t.id=? AND t.owner=?""", tid, owner)
    if not result:
        raise HTTPException(404, "任务不存在")
    result["art"] = media.document(tid)
    if result["asset"] and not result["art"]:
        # Display the legacy selection in its proper slot when editing V2.2.
        legacy = db.one("SELECT key FROM assets WHERE owner=? AND id=?",owner,result["asset"])
        if legacy and not legacy["key"].endswith(".txt"):
            role = "background" if legacy["key"].endswith(".mp4") else "actor"
            try:
                item = media.find(result["asset"],owner)
                result["art"] = dict(slots={role:result["asset"]},items={role:item})
            except PlanError:
                pass
            result["asset"] = None
    result["logs"] = db.rows("SELECT * FROM logs WHERE task=? ORDER BY rowid", tid)
    evaluation = db.one("SELECT document FROM evaluations WHERE task=?", tid)
    result["evaluation"] = json.loads(evaluation["document"]) if evaluation else None
    workflow = db.one("SELECT document FROM workflows WHERE task=?", tid)
    result["workflow"] = json.loads(workflow["document"]) if workflow else None
    result["conversation"] = worker.conversation(tid)
    result["usage"] = db.rows("SELECT role,model,incoming,outgoing,usd FROM usage WHERE task=? ORDER BY rowid", tid)
    result["checks"] = db.rows("SELECT attempt,passed,report FROM checks WHERE task=? ORDER BY rowid", tid)
    return result


@app.get("/{path:path}")
def frontend(path: str):
    if path.startswith("api/"):
        raise HTTPException(404, "接口不存在")
    name = path if path in {"app.js", "style.css", "arcade.png", "studio.js", "studio.css", "social.js", "social.css"} else "index.html"
    csp = (f"default-src 'self'; style-src 'self' 'unsafe-inline'; frame-src {config.ORIGIN}; "
           f"connect-src 'self' {config.ORIGIN}; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'")
    return FileResponse(config.ROOT / "public" / name, headers={"Content-Security-Policy": csp})
