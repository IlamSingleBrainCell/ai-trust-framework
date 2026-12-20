import json
import sqlite3
from contextlib import closing


def jsonl(path, event):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event) + "\n")


def sqlite(path, event):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS events(trace TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        db.execute("INSERT INTO events VALUES (?, ?)", (event["trace"], json.dumps(event)))


ADAPTERS = {"jsonl": jsonl, "sqlite": sqlite}
