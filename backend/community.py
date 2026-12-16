"""Published-game interactions and deterministic, per-viewer discovery."""
import math
from collections import Counter

from fastapi import HTTPException

from . import db

# Related mechanics also give a useful signal in a small catalogue.
FAMILIES = {"收集": "收集目标", "接物": "收集目标", "贪吃蛇": "收集目标",
            "自由挑战": "收集目标", "闪避": "生存挑战", "跳跃": "生存挑战", "打砖块": "反应挑战", "模拟经营": "生产经营"}


def rank(games):
    """Accumulate bounded signals. Never send another player's activity to the client."""
    affinities = Counter()
    signals = {}

    def interests(g):
        mode, _, world = g["tags"].partition(",")
        return [(("mode", mode), 4, mode + "玩法"), (("world", world), 3, world + "主题"),
                (("author", g["owner"]), 2, g["author"] + " 的其他作品"),
                (("family", FAMILIES.get(mode, mode)), 1, FAMILIES.get(mode, mode))]

    for game in games:
        weight = (5 * game["saved"] + 3 * game["liked"] + 2 * game.pop("discussed")
                  + min(game.pop("visits"), 3))
        signals[game["id"]] = weight
        for key, factor, _ in interests(game):
            affinities[key] += weight * factor

    def score(g):
        weight = signals[g["id"]]
        # Subtract the game itself so liking a work recommends related titles.
        matches = [(affinities[k] - weight * factor, label) for k, factor, label in interests(g)]
        best, label = max(matches)
        popularity = math.log1p(g["plays"] + 3 * g["likes"] + 2 * g["comments"])
        if best:
            g["reason"] = "你可能喜欢" + label
        elif weight:
            g["reason"] = "回顾互动过的游戏"
        else:
            g["reason"] = "社区热门" if popularity else "新作推荐"
        return (best > 0, weight == 0, sum(v for v, _ in matches), popularity, g["published"])

    for index, game in enumerate(sorted(games, key=score, reverse=True)):
        game["rank"] = index
    return games


def feed(query, viewer):
    # Keep the original newest-first API order. The recommendation view uses rank.
    rows = db.rows(f"""
        WITH catalog AS ({query} WHERE g.published IS NOT NULL),
        reactions AS (
            SELECT game, sum(kind='like') AS likes,
                   max(owner=?1 AND kind='like') AS liked, max(owner=?1 AND kind='save') AS saved
            FROM game_reactions GROUP BY game
        ), discussion AS (
            SELECT game, count(*) AS comments, max(owner=?1) AS discussed
            FROM game_comments GROUP BY game
        )
        SELECT c.*, coalesce(r.likes,0) AS likes, coalesce(r.liked,0) AS liked,
               coalesce(r.saved,0) AS saved, coalesce(d.comments,0) AS comments,
               coalesce(d.discussed,0) AS discussed, coalesce(h.visits,0) AS visits
        FROM catalog c JOIN games seq ON seq.id=c.id LEFT JOIN reactions r ON r.game=c.id LEFT JOIN discussion d ON d.game=c.id
        LEFT JOIN game_history h ON h.game=c.id AND h.owner=?1
        ORDER BY c.published DESC, seq.rowid DESC""", viewer)
    for game in rows:
        game["liked"], game["saved"] = bool(game["liked"]), bool(game["saved"])
    return rank(rows)


def record_play(gid, viewer):
    with db.connect(write=True) as conn:
        conn.execute("UPDATE games SET plays=plays+1 WHERE id=? AND published IS NOT NULL", (gid,))
        if viewer:
            conn.execute("""INSERT INTO game_history(owner,game,visits) VALUES(?,?,1)
                          ON CONFLICT(owner,game) DO UPDATE SET visits=visits+1""", (viewer, gid))


def require_public(conn, gid):
    if not conn.execute("SELECT 1 FROM games WHERE id=? AND published IS NOT NULL", (gid,)).fetchone():
        raise HTTPException(404, "游戏不存在或尚未发布")


def react(gid, owner, body):
    kind, enabled = body.get("kind"), body.get("enabled")
    if kind not in ("like", "save") or type(enabled) is not bool:
        raise HTTPException(400, "请指定点赞或收藏状态")
    with db.connect(write=True) as conn:
        require_public(conn, gid)
        if enabled:
            conn.execute("INSERT OR IGNORE INTO game_reactions(game,owner,kind) VALUES(?,?,?)",
                         (gid, owner, kind))
        else:
            conn.execute("DELETE FROM game_reactions WHERE game=? AND owner=? AND kind=?", (gid, owner, kind))
        count = conn.execute("SELECT count(*) FROM game_reactions WHERE game=? AND kind='like'", (gid,)).fetchone()[0]
    return dict(kind=kind, enabled=enabled, likes=count)


def comments(gid, viewer, before):
    if before is not None and not 0 < before < 2**63:
        raise HTTPException(400, "无效评论位置")
    with db.connect() as conn:
        require_public(conn, gid)
        rows = conn.execute("""SELECT c.id, c.owner, u.name AS author, c.created, c.body, c.owner=? AS mine
                             FROM game_comments c JOIN users u ON u.id=c.owner
                             WHERE c.game=? AND c.id<? ORDER BY c.id DESC LIMIT 21""",
                            (viewer, gid, before or 2**63 - 1)).fetchall()
        count = conn.execute("SELECT count(*) FROM game_comments WHERE game=?", (gid,)).fetchone()[0]
    return dict(items=[dict(row, mine=bool(row["mine"])) for row in rows[:20]],
                next=rows[19]["id"] if len(rows)>20 else None, count=count)


def add_comment(gid, owner, body):
    message = body.get("text")
    if not isinstance(message, str) or not 1 <= len(message.strip()) <= 500 or "\x00" in message:
        raise HTTPException(400, "评论需为 1 至 500 字")
    with db.connect(write=True) as conn:
        require_public(conn, gid)
        row = conn.execute("INSERT INTO game_comments(game,owner,body,created) VALUES(?,?,?,?)",
                           (gid, owner, message.strip(), db.now()))
        return {"id": row.lastrowid}


def remove_comment(gid, owner, cid):
    with db.connect(write=True) as conn:
        require_public(conn, gid)
        if not 0 < cid < 2**63 or not conn.execute(
                "DELETE FROM game_comments WHERE id=? AND game=? AND owner=?", (cid, gid, owner)).rowcount:
            raise HTTPException(404, "评论不存在或无权删除")
    return {"ok": True}
