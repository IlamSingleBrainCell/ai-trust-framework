"""PostgreSQL control data, entitlements and tenant-scoped service credentials."""
import hashlib
import json
import os
import secrets
from decimal import Decimal

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .commercial import EDITIONS
from . import customers, market, builder
from ..knowledge import identifier
from ..modules.data import validate
from ..security import Forbidden, Unauthorized


SCHEMA = """
CREATE TABLE IF NOT EXISTS at_plans(
    name text PRIMARY KEY, daily_requests int NOT NULL CHECK(daily_requests > 0),
    daily_micros bigint NOT NULL CHECK(daily_micros >= 0),
    workflows boolean NOT NULL, api_keys boolean NOT NULL);
INSERT INTO at_plans VALUES ('starter',100,0,false,false), ('team',1000,5000000,true,true),
    ('enterprise',10000,50000000,true,true) ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS at_spaces(
    workspace text PRIMARY KEY, organization text NOT NULL, plan text REFERENCES at_plans NOT NULL,
    enabled boolean NOT NULL DEFAULT true, documents jsonb NOT NULL, version bigint NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS at_members(
    workspace text REFERENCES at_spaces, actor text, roles text[] NOT NULL,
    PRIMARY KEY(workspace,actor));
CREATE TABLE IF NOT EXISTS at_keys(
    workspace text REFERENCES at_spaces, id text, digest text NOT NULL UNIQUE,
    issued timestamptz DEFAULT now(), revoked boolean DEFAULT false, PRIMARY KEY(workspace,id));
CREATE TABLE IF NOT EXISTS at_daily(
    workspace text REFERENCES at_spaces, day date, requests bigint DEFAULT 0,
    micros numeric(30,0) DEFAULT 0, tokens bigint DEFAULT 0, unknowns bigint DEFAULT 0,
    PRIMARY KEY(workspace,day));
CREATE TABLE IF NOT EXISTS at_runs(
    workspace text REFERENCES at_spaces, id text, revision integer NOT NULL,
    state bytea NOT NULL, PRIMARY KEY(workspace,id));
CREATE TABLE IF NOT EXISTS at_history(
    workspace text REFERENCES at_spaces, created timestamptz DEFAULT now(), event jsonb NOT NULL);
CREATE INDEX IF NOT EXISTS at_history_scope ON at_history(workspace,created DESC);
CREATE TABLE IF NOT EXISTS at_scores(
    workspace text REFERENCES at_spaces, created timestamptz DEFAULT now(),
    fingerprint text NOT NULL, result jsonb NOT NULL);
ALTER TABLE at_spaces ADD COLUMN IF NOT EXISTS license_revision bigint NOT NULL DEFAULT 0;
ALTER TABLE at_spaces ADD COLUMN IF NOT EXISTS license_until timestamptz;
ALTER TABLE at_spaces ADD COLUMN IF NOT EXISTS license_id text;
ALTER TABLE at_daily ADD COLUMN IF NOT EXISTS reported_at timestamptz;
"""

DAY = "(CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date"
ROLES = {"admin", "user", "operator", "reviewer"}


class Quota(Exception):
    pass


def actor_id(issuer, subject):
    if not isinstance(subject, str) or not subject.strip() or len(subject) > 512:
        raise ValueError("invalid subject")
    return hashlib.sha256(json.dumps([issuer, subject]).encode()).hexdigest()


def key_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Store:
    def __init__(self, dsn=None):
        self.dsn = dsn or os.environ["AITRUST_ENTERPRISE_DSN"]

    def connect(self):
        return psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=5)

    def init(self):
        with self.connect() as db:
            db.execute(SCHEMA + customers.SCHEMA + builder.SCHEMA)
            market.initialize(db)

    def create(self, org, workspace, plan, actor, docs, *, onboard=False, customer_name=None):
        if onboard and plan != "starter":
            raise Forbidden("onboarding is Community only")
        if not validate(docs):
            raise ValueError("provide workspace knowledge")
        with self.connect() as db:
            db.execute("INSERT INTO at_spaces(organization,workspace,plan,documents) VALUES(%s,%s,%s,%s)",
                       (identifier(org), identifier(workspace), identifier(plan), Jsonb(docs)))
            db.execute("INSERT INTO at_members VALUES(%s,%s,%s)", (workspace, actor, ["admin","user"] if onboard else ["admin"]))
            if onboard:
                db.execute("UPDATE at_spaces SET customer_name=%s WHERE workspace=%s",(customer_name,workspace))
                customers.notify(db,workspace,"Welcome to your Community workspace.")
            self.log(db, workspace, "platform", "created", plan)

    def configure(self, space, plan, enabled):
        with self.connect() as db:
            if not db.execute("""UPDATE at_spaces SET plan=%s,enabled=%s,version=version+1
                               WHERE workspace=%s AND (license_revision=0 OR plan=%s)""", (plan, enabled, space, plan)).rowcount:
                raise ValueError("unknown workspace")
            if not enabled or not db.execute("SELECT api_keys FROM at_plans WHERE name=%s",(plan,)).fetchone()["api_keys"]:
                db.execute("UPDATE at_keys SET revoked=true WHERE workspace=%s", (space,))
            self.log(db, space, "platform", "configured", plan if enabled else "suspended")

    @staticmethod
    def log(db, w, actor, action, target):
        db.execute("INSERT INTO at_history(workspace,event) VALUES(%s,%s)",
                   (w, Jsonb(dict(actor=actor, action=action, target=target))))

    def policy(self, w, db, lock=False):
        row = db.execute("""SELECT workspace,organization,version,plugins,p.name AS plan,daily_requests,daily_micros,
                            s.plan<>p.name AS trial,workflows,api_keys AND s.plan=p.name AS api_keys,license_revision,license_until<=now() AS expired FROM at_spaces s JOIN at_plans p ON p.name=CASE
                            WHEN s.plan='starter' AND license_revision=0 AND trial_until>now()
                            THEN 'team' ELSE s.plan END
                            WHERE workspace=%s AND enabled""" + (" FOR SHARE" if lock else ""), (w,)).fetchone()
        if not row:
            raise Forbidden("workspace unavailable")
        trial = row.pop("trial")
        expired = row.pop("expired")
        revision = row.pop("license_revision")
        if expired or (os.getenv("AITRUST_REQUIRE_LICENSE") == "1" and row["plan"] != "starter" and not revision and not trial):
            raise Forbidden("inactive license")
        roots = row.pop("plugins")
        if roots:
            row["installed"] = roots
            row["plugins"] = market.active(db,roots,row)
        return row

    def require_admin(self, db, w, actor):
        # Serialize membership and credential changes with workspace suspension.
        if not db.execute("SELECT 1 FROM at_spaces WHERE workspace=%s AND enabled FOR UPDATE", (w,)).fetchone():
            raise Forbidden("workspace unavailable")
        if not db.execute("""SELECT 1 FROM at_members WHERE workspace=%s AND actor=%s
                          AND 'admin'=ANY(roles)""", (w,actor)).fetchone():
            raise Forbidden("membership changed")
        return self.policy(w,db)

    def member(self, w, actor, target, roles):
        if target == actor or not set(roles) <= ROLES:
            raise ValueError("invalid roles or self modification")
        with self.connect() as db:
            self.require_admin(db,w,actor)
            if roles:
                db.execute("""INSERT INTO at_members VALUES(%s,%s,%s)
                              ON CONFLICT(workspace,actor) DO UPDATE SET roles=EXCLUDED.roles""",
                           (w, target, sorted(set(roles))))
            else:
                db.execute("DELETE FROM at_members WHERE workspace=%s AND actor=%s", (w,target))
            self.log(db, w, actor, "membership", {"actor":target,"roles":roles})

    def key(self, w, actor, operation, kid=None):
        with self.connect() as db:
            self.require_admin(db,w,actor)
            if operation not in ("issue", "rotate", "revoke"):
                raise ValueError("invalid operation")
            if operation != "revoke" and not self.policy(w, db, True)["api_keys"]:
                raise Forbidden("keys disabled")
            if operation != "issue":
                if not db.execute("""UPDATE at_keys SET revoked=true
                                   WHERE workspace=%s AND id=%s AND NOT revoked""", (w,kid)).rowcount:
                    raise ValueError("unknown or revoked key")
                self.log(db, w, actor, "revoked", kid)
            if operation == "revoke":
                return {"revoked":kid}
            secret = "atk_" + secrets.token_urlsafe(32)
            new_id = secrets.token_hex(12)
            db.execute("INSERT INTO at_keys(workspace,id,digest) VALUES(%s,%s,%s)",
                       (w,new_id,key_digest(secret)))
            self.log(db, w, actor, "issued", new_id)
            return {"id":new_id, "secret":secret}

    def authorize(self, w, identity, required, action):
        actor, tenant, claimed = identity
        if tenant != w:
            raise Forbidden("wrong tenant")
        with self.connect() as db:
            policy = self.policy(w, db, True)
            if actor is None:
                if required != "user" or not policy["api_keys"]:
                    raise Forbidden("ask only")
                row = db.execute("""SELECT id FROM at_keys WHERE workspace=%s AND digest=%s
                                    AND NOT revoked FOR SHARE""", (w,claimed)).fetchone()
                if not row:
                    raise Unauthorized("invalid credential")
                actor, roles = "key_" + row["id"], ["user"]
            else:
                row = db.execute("SELECT roles FROM at_members WHERE workspace=%s AND actor=%s FOR SHARE",
                                 (w,actor)).fetchone()
                roles = sorted(set(row["roles"]) & set(claimed)) if row else []
            if required not in roles or (action in ("start","approve","reject","status") and not policy["workflows"]):
                raise Forbidden("missing entitlement")
            if action in ("ask", "tool", "start", "preview"):
                charged = db.execute(f"""INSERT INTO at_daily(workspace,day,requests) VALUES(%s,{DAY},1)
                    ON CONFLICT(workspace,day) DO UPDATE SET requests=at_daily.requests+1
                    WHERE at_daily.requests < %s""", (w,policy["daily_requests"]))
                if not charged.rowcount:
                    raise Quota
            return (actor,w,roles), policy

    def overview(self, w, fingerprint):
        with self.connect() as db:
            policy = self.policy(w, db)
            usage = db.execute(f"""SELECT requests,micros,tokens,unknowns FROM at_daily
                                   WHERE workspace=%s AND day={DAY}""", (w,)).fetchone()
            usage = usage or dict(requests=0,micros=0,tokens=0,unknowns=0)
            usage["charged_usd"] = str(Decimal(usage.pop("micros"))/1000000)
            members = db.execute("SELECT actor,roles FROM at_members WHERE workspace=%s ORDER BY actor", (w,)).fetchall()
            keys = db.execute("SELECT id,issued,revoked FROM at_keys WHERE workspace=%s ORDER BY issued DESC", (w,)).fetchall()
            trust = db.execute("""SELECT result FROM at_scores WHERE workspace=%s AND fingerprint=%s
                                ORDER BY created DESC LIMIT 1""", (w,fingerprint)).fetchone()
            subscription = db.execute("""SELECT license_revision AS revision,CASE WHEN trial_until>now() AND plan='starter' AND license_revision=0
                                       THEN trial_until ELSE license_until END AS expires
                                       FROM at_spaces WHERE workspace=%s""",(w,)).fetchone()
            subscription["edition"] = EDITIONS.get(policy["plan"],policy["plan"])
            trend = db.execute("""SELECT day,requests,tokens,micros::text AS charged_micros FROM at_daily
                               WHERE workspace=%s ORDER BY day DESC LIMIT 7""",(w,)).fetchall()
            return dict(policy=policy, usage=usage, members=members, keys=keys, subscription=subscription,trend=trend,
                        trust=trust["result"] if trust else None)
