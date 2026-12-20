"""Opt-in conversation storage for trusted, server-assigned session IDs."""
import json
import os
import sqlite3
import time
from collections import deque
from contextlib import closing


class Recent:
    def __init__(self, cfg):
        self.cfg = cfg
        self.rows = {}

    def append(self, session, question, answer):
        now = time.time()
        self.rows = {k: v for k, v in self.rows.items() if v and v[-1][0] > now}
        self.rows.setdefault(session, deque(maxlen=self.cfg["turns"])).append(
            (now + self.cfg["ttl_seconds"], question, answer))

    def history(self, session):
        return [(q, a) for expiry, q, a in self.rows.get(session, ()) if expiry > time.time()]

    def forget(self, session):
        self.rows.pop(session, None)


class Persistent:
    def __init__(self, cfg):
        self.cfg = cfg
        directory = cfg["directory"] / cfg["tenant"]
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "history.sqlite"
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS turns(
                id INTEGER PRIMARY KEY, session TEXT, expires REAL, question TEXT, answer TEXT)""")

    def append(self, session, question, answer):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM turns WHERE expires<=?", (time.time(),))
            db.execute("INSERT INTO turns(session,expires,question,answer) VALUES(?,?,?,?)",
                       (session, time.time()+self.cfg["ttl_seconds"], question, answer))
            db.execute("""DELETE FROM turns WHERE session=? AND id NOT IN
                       (SELECT id FROM turns WHERE session=? ORDER BY id DESC LIMIT ?)""",
                       (session, session, self.cfg["turns"]))

    def history(self, session):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("""SELECT question,answer FROM turns WHERE session=? AND expires>?
                              ORDER BY id""", (session, time.time())).fetchall()

    def forget(self, session):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM turns WHERE session=?", (session,))


class Redis:
    def __init__(self, cfg):
        import redis
        self.db = redis.Redis.from_url(os.environ["AITRUST_REDIS_URL"], socket_timeout=5,
                                       socket_connect_timeout=5, decode_responses=True)
        self.cfg = cfg

    def key(self, session):
        return "aitrust:" + self.cfg["tenant"] + ":" + session

    def append(self, session, question, answer):
        key = self.key(session)
        ttl = self.cfg["ttl_seconds"]
        with self.db.pipeline() as pipe:
            pipe.rpush(key, json.dumps([time.time()+ttl, question, answer]))
            pipe.ltrim(key, -self.cfg["turns"], -1)
            pipe.expire(key, ttl)
            pipe.execute()

    def history(self, session):
        rows = self.db.lrange(self.key(session), -self.cfg["turns"], -1)
        return [(q, a) for expiry, q, a in map(json.loads, rows) if expiry > time.time()]

    def forget(self, session):
        self.db.delete(self.key(session))


MEMORY = {"recent": Recent, "sqlite": Persistent, "redis": Redis}
