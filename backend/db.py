"""SQLite connections are short-lived. Never hold a transaction during a model call."""
import sqlite3
import time
from contextlib import contextmanager

from . import config

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, email TEXT UNIQUE, name TEXT, password TEXT);
CREATE TABLE IF NOT EXISTS profiles(
    owner TEXT PRIMARY KEY REFERENCES users, bio TEXT NOT NULL,
    avatar INTEGER NOT NULL CHECK(avatar BETWEEN 0 AND 5));
CREATE TABLE IF NOT EXISTS follows(
    follower TEXT NOT NULL REFERENCES users, creator TEXT NOT NULL REFERENCES users, created INTEGER NOT NULL,
    PRIMARY KEY(follower,creator), CHECK(follower<>creator));
CREATE INDEX IF NOT EXISTS fans_by_creator ON follows(creator,created DESC);
CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, owner TEXT REFERENCES users, expires INTEGER);
CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY, owner TEXT REFERENCES users, key TEXT, size INTEGER);
CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, owner TEXT REFERENCES users, prompt TEXT, asset TEXT REFERENCES assets, mode TEXT, state TEXT, step TEXT, error TEXT, created INTEGER);
CREATE TABLE IF NOT EXISTS visual_assets(
    asset TEXT PRIMARY KEY REFERENCES assets, info TEXT NOT NULL, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS artwork(
    task TEXT PRIMARY KEY REFERENCES tasks, document TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS evaluations(
    task TEXT PRIMARY KEY REFERENCES tasks, document TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS model_budget(
    task TEXT PRIMARY KEY REFERENCES tasks, calls INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS workflows(
    task TEXT PRIMARY KEY REFERENCES tasks, document TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS logs(task TEXT REFERENCES tasks, agent TEXT, detail TEXT, at INTEGER);
CREATE TABLE IF NOT EXISTS games(id TEXT PRIMARY KEY REFERENCES tasks, owner TEXT REFERENCES users, title TEXT, description TEXT, tags TEXT, cover INTEGER, published INTEGER, plays INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS game_reactions(
    game TEXT NOT NULL REFERENCES games, owner TEXT NOT NULL REFERENCES users,
    kind TEXT NOT NULL CHECK(kind IN ('like','save')), PRIMARY KEY(game,owner,kind));
CREATE TABLE IF NOT EXISTS game_comments(
    id INTEGER PRIMARY KEY AUTOINCREMENT, game TEXT NOT NULL REFERENCES games,
    owner TEXT NOT NULL REFERENCES users, body TEXT NOT NULL CHECK(length(body) BETWEEN 1 AND 500),
    created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS comments_by_game ON game_comments(game,id DESC);
CREATE TABLE IF NOT EXISTS game_history(
    owner TEXT NOT NULL REFERENCES users, game TEXT NOT NULL REFERENCES games,
    visits INTEGER NOT NULL, PRIMARY KEY(owner,game));
CREATE TABLE IF NOT EXISTS versions(game TEXT REFERENCES games, version INTEGER, manifest TEXT, spec TEXT, PRIMARY KEY(game,version));
CREATE TABLE IF NOT EXISTS revisions(task TEXT PRIMARY KEY REFERENCES tasks, parent TEXT REFERENCES tasks, root TEXT, turn INTEGER);
CREATE INDEX IF NOT EXISTS revisions_root ON revisions(root,turn);
CREATE TABLE IF NOT EXISTS project_settings(root TEXT PRIMARY KEY REFERENCES tasks, archived INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS remix_permissions(game TEXT PRIMARY KEY REFERENCES games, enabled INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS studio_ops(
    task TEXT PRIMARY KEY REFERENCES tasks, kind TEXT NOT NULL, source TEXT NOT NULL,
    build INTEGER NOT NULL, changes TEXT NOT NULL, FOREIGN KEY(source,build) REFERENCES versions(game,version));
CREATE TABLE IF NOT EXISTS studio_notes(
    id TEXT PRIMARY KEY,owner TEXT NOT NULL REFERENCES users,prompt TEXT NOT NULL,
    parent TEXT REFERENCES tasks,asset TEXT REFERENCES assets,art TEXT NOT NULL,updated INTEGER,revision INTEGER);
CREATE INDEX IF NOT EXISTS studio_notes_owner ON studio_notes(owner,updated);
CREATE TABLE IF NOT EXISTS usage(task TEXT REFERENCES tasks, role TEXT, model TEXT, incoming INTEGER, outgoing INTEGER, usd REAL, at INTEGER);
CREATE INDEX IF NOT EXISTS usage_by_task ON usage(task);
CREATE TABLE IF NOT EXISTS checks(task TEXT REFERENCES tasks, attempt INTEGER, passed INTEGER, report TEXT, at INTEGER);
CREATE INDEX IF NOT EXISTS checks_by_task ON checks(task);
CREATE INDEX IF NOT EXISTS tasks_by_owner ON tasks(owner,created);
CREATE INDEX IF NOT EXISTS tasks_by_state ON tasks(state,created);
CREATE INDEX IF NOT EXISTS logs_by_task ON logs(task);
"""


def now():
    return time.time_ns() // 1_000_000


@contextmanager
def connect(*, write=False):
    conn = sqlite3.connect(config.DATA / "db/orbit.sqlite", timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        with conn:
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
    finally:
        conn.close()


def initialize():
    (config.DATA / "db").mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA)


def one(sql, *args):
    with connect() as conn:
        row = conn.execute(sql, args).fetchone()
        return dict(row) if row else None


def rows(sql, *args):
    with connect() as conn:
        return [dict(r) for r in conn.execute(sql, args)]


def execute(sql, *args):
    with connect(write=True) as conn:
        return conn.execute(sql, args).rowcount
