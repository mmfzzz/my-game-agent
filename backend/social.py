"""Public creator pages, relationship graph and non-personalized charts."""
import json
from types import SimpleNamespace

from fastapi import HTTPException

from . import db, studio, worker
from .planner import MODES

# Keep the public projection explicit. No prompts, storage keys, programs or saves.
CATALOG = """
SELECT g.id,g.title,g.description,g.cover,g.tags,g.published,g.plays,g.owner,u.name author,
       (SELECT count(*) FROM game_reactions WHERE game=g.id AND kind='like') likes,
       (SELECT count(*) FROM game_comments WHERE game=g.id) comments
FROM games g JOIN users u ON u.id=g.owner
WHERE g.published IS NOT NULL AND EXISTS(SELECT 1 FROM versions WHERE game=g.id)
"""
PERSON = """
SELECT u.id,u.name,coalesce(p.bio,'') bio,coalesce(p.avatar,0) avatar,
       (SELECT count(*) FROM follows WHERE creator=u.id) fans,
       (SELECT count(*) FROM follows WHERE follower=u.id) following,
       EXISTS(SELECT 1 FROM follows WHERE follower=? AND creator=u.id) followed
FROM users u LEFT JOIN profiles p ON p.owner=u.id
"""
PAGE = 24


def person(uid, viewer):
    user = db.one(PERSON + " WHERE u.id=?", viewer, uid)
    if not user:
        raise HTTPException(404, "找不到这位创作者")
    user["followed"] = bool(user["followed"])
    return user


def edit(owner, body):
    name, bio, avatar = (body.get(key) for key in ("name", "bio", "avatar"))
    if (not isinstance(name, str) or not 1 <= len(name.strip()) <= 16
            or not all(c.isprintable() for c in name.strip())):
        raise HTTPException(400, "昵称需为 1 至 16 个可见字符")
    if not isinstance(bio, str) or len(bio) > 160 or "\x00" in bio:
        raise HTTPException(400, "简介最多 160 字")
    if type(avatar) is not int or not 0 <= avatar < 6:
        raise HTTPException(400, "请选择一个头像")
    with db.connect(write=True) as conn:
        conn.execute("UPDATE users SET name=? WHERE id=?", (name.strip(), owner))
        conn.execute("""INSERT INTO profiles(owner,bio,avatar) VALUES(?,?,?)
                        ON CONFLICT(owner) DO UPDATE SET bio=excluded.bio,avatar=excluded.avatar""",
                     (owner, bio.strip(), avatar))
    return person(owner, owner)


def follow(uid, owner, body):
    enabled = body.get("enabled")
    if uid == owner or type(enabled) is not bool:
        raise HTTPException(400, "无法关注自己或关注状态无效")
    with db.connect(write=True) as conn:
        if not conn.execute("SELECT 1 FROM users WHERE id=?", (uid,)).fetchone():
            raise HTTPException(404, "找不到这位创作者")
        if enabled:
            conn.execute("INSERT OR IGNORE INTO follows VALUES(?,?,?)", (owner, uid, db.now()))
        else:
            conn.execute("DELETE FROM follows WHERE follower=? AND creator=?", (owner, uid))
        count = conn.execute("SELECT count(*) FROM follows WHERE creator=?", (uid,)).fetchone()[0]
    return dict(followed=enabled, fans=count)


def page(query, params, offset):
    if not 0 <= offset < 2**63:
        raise HTTPException(400, "无效分页位置")
    rows = db.rows(query + " LIMIT ? OFFSET ?", *params, PAGE + 1, offset)
    return dict(items=rows[:PAGE], next=offset+PAGE if len(rows)>PAGE else None)


def profile(uid, viewer, tab, offset):
    user = person(uid, viewer)
    user.update(db.one(f"""SELECT count(*) works,coalesce(sum(plays),0) plays,
                       coalesce(sum(likes),0) likes FROM ({CATALOG} AND g.owner=?)""", uid))
    if tab in ("works", "feed"):
        if tab == "feed" and uid != viewer:
            raise HTTPException(403, "仅本人可以查看关注动态")
        condition = ("g.owner=?" if tab == "works" else
                     "g.owner IN (SELECT creator FROM follows WHERE follower=?)")
        data = page(CATALOG + " AND " + condition + " ORDER BY g.published DESC,g.rowid DESC",
                    (uid,), offset)
    elif tab in ("fans", "following"):
        relation = ("f.follower=u.id WHERE f.creator=?" if tab == "fans"
                    else "f.creator=u.id WHERE f.follower=?")
        data = page(PERSON + " JOIN follows f ON " + relation + " ORDER BY f.created DESC,f.rowid DESC",
                    (viewer, uid), offset)
    else:
        raise HTTPException(400, "未知主页栏目")
    return dict(creator=user, **data)


def rankings(sort, mode, offset):
    order = {"hot": "heat DESC,", "likes": "likes DESC,", "new": ""}
    if sort not in order or (mode and mode not in MODES.values()):
        raise HTTPException(400, "未知榜单或玩法")
    # One comment bonus per participating account. Private saves never affect charts.
    data = page(f"""WITH entries AS ({CATALOG} AND (?='' OR g.tags LIKE ?))
        SELECT *, plays + 3*likes + 2*(
            SELECT count(DISTINCT owner) FROM game_comments WHERE game=entries.id
        ) heat FROM entries ORDER BY {order[sort]} published DESC,id ASC""",
                (mode, mode + ",%"), offset)
    for index, item in enumerate(data["items"], offset + 1):
        item["position"] = index
    return dict(modes=list(MODES.values()), **data)


def detail(gid, viewer):
    game = db.one(CATALOG + " AND g.id=?", gid)
    if not game:
        raise HTTPException(404, "游戏不存在或尚未发布")
    spec = json.loads(db.one("SELECT spec FROM versions WHERE game=? ORDER BY version DESC LIMIT 1",
                             gid)["spec"])
    if all(key in spec for key in ("rule", "seconds", "target")):
        game.update(worker.instructions(SimpleNamespace(**spec)))
    reactions = db.rows("SELECT kind FROM game_reactions WHERE game=? AND owner=?", gid, viewer)
    game.update(liked={"kind": "like"} in reactions, saved={"kind": "save"} in reactions,
                creator=person(game["owner"], viewer))
    studio.access(game, viewer)
    if game["origin"] and not game["origin"]["id"]:
        game["origin"] = None
    game["related"] = db.rows(CATALOG + """
        AND g.id<>? ORDER BY (g.tags LIKE ?) DESC,(g.owner=?) DESC,g.published DESC,g.id LIMIT 3""",
        gid, game["tags"].split(",")[0]+",%", game["owner"])
    return game
