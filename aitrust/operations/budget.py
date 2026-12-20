"""Serialize USD reservations across local workers sharing an audit location."""
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING

from ..modules.gateway.managed import price
from ..providers import SYSTEM


class SpendLimit(Exception):
    pass


def micros(usd):
    return int((Decimal(usd) * 1_000_000).to_integral_value(rounding=ROUND_CEILING))


def today():
    return datetime.now(timezone.utc).date().isoformat()


class Budget:
    def __init__(self, engine, limit):
        if not re.fullmatch(r"[0-9]{1,9}(\.[0-9]{1,6})?", limit) or micros(limit) <= 0:
            raise ValueError("set a positive USD limit with at most six decimal places")
        self.limit = micros(limit)
        if not engine.router or any(price(r, 1, 1) is None for r in engine.router.routes.values()):
            raise ValueError("a daily budget requires priced managed routes")
        self.tenant = engine.cfg["knowledge"]["tenant"]
        self.maximum = engine.router.cfg["max_tokens"]
        audit = engine.cfg["operations"]["audit"]
        self.path = audit.with_name(audit.name + ".budget.sqlite")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS spend(
                tenant TEXT, day TEXT, amount INTEGER NOT NULL, PRIMARY KEY(tenant,day))""")

    def estimate(self, route, question, docs):
        prompt = json.dumps({"question": question, "evidence": docs}, ensure_ascii=False)
        # One token per UTF-8 byte plus framing headroom and the route output cap.
        incoming = len((SYSTEM + prompt).encode()) + 512
        return micros(price(route, incoming, self.maximum))

    def reserve(self, route, question, docs):
        amount = self.estimate(route, question, docs)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            day = today()
            db.execute("INSERT OR IGNORE INTO spend VALUES(?,?,0)", (self.tenant, day))
            changed = db.execute("""UPDATE spend SET amount=amount+?
                WHERE tenant=? AND day=? AND amount<=?""",
                (amount, self.tenant, day, self.limit-amount))
            if changed.rowcount != 1:
                raise SpendLimit
        return day, amount

    def settle(self, reservation, estimated):
        day, held = reservation
        if estimated is None:
            return
        actual = micros(estimated)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE spend SET amount=amount+? WHERE tenant=? AND day=?",
                       (actual-held, self.tenant, day))

    def snapshot(self):
        day = today()
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT amount FROM spend WHERE tenant=? AND day=?", (self.tenant, day)).fetchone()
        used = row[0] if row else 0
        return {"day_utc": day, "limit_usd": str(Decimal(self.limit)/1_000_000),
                "charged_or_reserved_usd": str(Decimal(used)/1_000_000),
                "remaining_usd": str(Decimal(max(0, self.limit-used))/1_000_000)}
