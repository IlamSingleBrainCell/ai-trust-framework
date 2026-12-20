"""Local workflow checkpoints and a metadata-only event history."""
import json
import sqlite3
import time
from contextlib import closing


class Journal:
    def __init__(self, path, tenant):
        self.path = path
        self.tenant = tenant
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS runs(
                tenant TEXT, id TEXT, revision INTEGER, state TEXT, PRIMARY KEY(tenant,id))""")
            db.execute("""CREATE TABLE IF NOT EXISTS events(
                tenant TEXT, id TEXT, revision INTEGER, timestamp REAL, step TEXT,
                status TEXT, actor TEXT, PRIMARY KEY(tenant,id,revision))""")

    def read(self, run_id):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT state FROM runs WHERE tenant=? AND id=?",
                             (self.tenant, run_id)).fetchone()
        if not row:
            raise ValueError("unknown workflow run")
        return json.loads(row[0])

    def save(self, state, status, step, actor):
        previous = state["revision"]
        state.update(status=status, revision=previous+1)
        data = json.dumps(state, allow_nan=False)
        with closing(sqlite3.connect(self.path)) as db, db:
            if previous == 0:
                db.execute("INSERT INTO runs VALUES(?,?,?,?)",
                           (self.tenant, state["id"], 1, data))
            else:
                changed = db.execute("""UPDATE runs SET revision=?, state=?
                         WHERE tenant=? AND id=? AND revision=?""",
                         (previous+1, data, self.tenant, state["id"], previous))
                if changed.rowcount != 1:
                    raise ValueError("run already advanced")
            db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?)",
                       (self.tenant, state["id"], previous+1, time.time(), step, status, actor))
