"""Bind the existing request engine to workspace-owned PostgreSQL state."""
import copy
from threading import RLock

from psycopg.types.json import Jsonb

from .. import Engine
from ..marketplace import configure
from ..agents.journal import Journal
from ..centre.adapters import digest
from ..modules.gateway.managed import price
from ..operations.budget import Budget, SpendLimit, micros
from ..security import Forbidden
from .store import DAY


class SharedJournal(Journal):
    def __init__(self, store, tenant, cipher):
        if cipher is None:
            raise ValueError("encrypted workflow storage required")
        self.store, self.tenant, self.cipher = store, tenant, cipher

    def read(self, run_id):
        with self.store.connect() as db:
            row = db.execute("SELECT state,revision FROM at_runs WHERE workspace=%s AND id=%s",
                             (self.tenant,run_id)).fetchone()
            if not row:
                raise ValueError("unknown workflow run")
            return self.decode(run_id, row["state"], row["revision"])

    def save(self, state, status, step, actor):
        previous = state["revision"]
        updated = dict(state, status=status, revision=previous+1)
        data = self.encode(updated)
        with self.store.connect() as db:
            if not self.store.policy(self.tenant, db, True)["workflows"]:
                raise Forbidden("workflow disabled")
            if previous:
                result = db.execute("""UPDATE at_runs SET revision=revision+1,state=%s
                                   WHERE workspace=%s AND id=%s AND revision=%s""",
                                    (data,self.tenant,state["id"],previous))
                if not result.rowcount:
                    raise ValueError("run already advanced")
            else:
                db.execute("INSERT INTO at_runs VALUES(%s,%s,1,%s)", (self.tenant,state["id"],data))
            self.store.log(db,self.tenant,actor,status,{"run":state["id"],"step":step,"revision":previous+1})
        state.update(updated)


class SharedBudget(Budget):
    def __init__(self, store, engine):
        self.store = store
        self.tenant = engine.cfg["knowledge"]["tenant"]
        self.maximum = engine.router.cfg["max_tokens"]
        if any(price(route,1,1) is None for route in engine.router.routes.values()):
            raise ValueError("enterprise managed routes require both prices")

    def reserve(self, route, question, docs):
        amount = self.estimate(route,question,docs)
        with self.store.connect() as db:
            limit = self.store.policy(self.tenant, db, True)["daily_micros"]
            if amount > limit:
                raise SpendLimit
            row = db.execute(f"""INSERT INTO at_daily(workspace,day,micros) VALUES(%s,{DAY},%s)
                ON CONFLICT(workspace,day) DO UPDATE SET micros=at_daily.micros+EXCLUDED.micros
                WHERE at_daily.micros+EXCLUDED.micros<=%s RETURNING day""",
                (self.tenant,amount,limit)).fetchone()
            if not row:
                raise SpendLimit
            return row["day"],amount

    def settle(self, reservation, estimated):
        if estimated is None:
            return
        day, held = reservation
        with self.store.connect() as db:
            db.execute("UPDATE at_daily SET micros=micros+%s WHERE workspace=%s AND day=%s",
                       (micros(estimated)-held,self.tenant,day))

    def snapshot(self):
        with self.store.connect() as db:
            policy = self.store.policy(self.tenant, db)
            row = db.execute(f"SELECT micros FROM at_daily WHERE workspace=%s AND day={DAY}",
                             (self.tenant,)).fetchone()
            return {"charged_micros":int(row["micros"]) if row else 0, "limit_micros":policy["daily_micros"]}


class Runtime:
    def __init__(self, cfg, store):
        if not cfg["security"]["enabled"] or cfg["telemetry"]["daily_budget_usd"]:
            raise ValueError("enterprise requires secure mode and plan-based budgets")
        if cfg["retrieval"]["provider"] not in ("keyword","jaccard") or cfg["model"]["provider"] == "chat":
            raise ValueError("select keyword or jaccard and a local or priced managed model")
        self.cfg, self.store = cfg, store
        self.auth = Engine(cfg).security
        self.cache = {}
        self.lock = RLock()

    def engine(self, policy):
        w = policy["workspace"]
        with self.lock:
            if w in self.cache and self.cache[w][0] == policy:
                return self.cache[w][1]
            with self.store.connect() as db:
                row = db.execute("SELECT documents FROM at_spaces WHERE workspace=%s AND enabled AND version=%s",
                                 (w,policy["version"])).fetchone()
            if not row:
                raise Forbidden("configuration changed")
            docs = row["documents"]
            cfg = copy.deepcopy(self.cfg)
            cfg["knowledge"]["tenant"] = w
            cfg["enterprise"] = dict(policy,source_digest=digest(docs))
            configure(cfg,policy.get("plugins",{}))
            engine = Engine(cfg)
            if policy.get("plugins") and cfg["workflow"]["plan"]:
                from ..agents.plan import validate_plan
                validate_plan(engine)
            engine.adapters["data"] = lambda path: docs
            engine.adapters["storage"] = self.sink(w)
            if engine.router:
                engine.ops.budget = SharedBudget(self.store,engine)
            if cfg["workflow"]["plan"]:
                engine.journal = SharedJournal(self.store,w,engine.security.cipher)
            self.cache[w] = (policy,engine)
            return engine

    def sink(self, w):
        def write(path, event):
            attempts = event.get("attempts", [])
            with self.store.connect() as db:
                db.execute("INSERT INTO at_history(workspace,event) VALUES(%s,%s)", (w,Jsonb(event)))
                if attempts:
                    tokens = sum((a["input_tokens"] or 0)+(a["output_tokens"] or 0) for a in attempts)
                    unknown = sum(a["estimated_usd"] is None for a in attempts)
                    db.execute(f"""INSERT INTO at_daily(workspace,day,tokens,unknowns) VALUES(%s,{DAY},%s,%s)
                        ON CONFLICT(workspace,day) DO UPDATE SET tokens=at_daily.tokens+EXCLUDED.tokens,
                        unknowns=at_daily.unknowns+EXCLUDED.unknowns""", (w,tokens,unknown))
        return write
