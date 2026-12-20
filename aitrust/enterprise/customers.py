"""Workspace billing portal and trusted operator reporting."""
import os
import re
from urllib.parse import urlsplit

from ..security import Forbidden, Unavailable
from ..security.services import exchange, validate_url

SCHEMA = """
ALTER TABLE at_spaces ADD COLUMN IF NOT EXISTS customer_name text;
ALTER TABLE at_spaces ADD COLUMN IF NOT EXISTS trial_until timestamptz;
CREATE TABLE IF NOT EXISTS at_invoices(
    workspace text REFERENCES at_spaces, number text NOT NULL, plan text NOT NULL,
    amount_minor bigint NOT NULL CHECK(amount_minor>=0), currency text NOT NULL,
    created timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(workspace,number));
CREATE INDEX IF NOT EXISTS at_invoice_time ON at_invoices(workspace,created DESC);
CREATE TABLE IF NOT EXISTS at_notices(
    id bigserial PRIMARY KEY, workspace text REFERENCES at_spaces,
    message text NOT NULL, created timestamptz NOT NULL DEFAULT now(), seen boolean DEFAULT false);
CREATE INDEX IF NOT EXISTS at_notice_time ON at_notices(workspace,id DESC);
"""


def notify(db, workspace, message):
    db.execute("INSERT INTO at_notices(workspace,message) VALUES(%s,%s)",(workspace,message))


def receipt(db, workspace, plan, invoice):
    if (not isinstance(invoice,dict) or set(invoice) != {"number","amount_minor","currency"}
            or type(invoice["amount_minor"]) is not int or not 0 <= invoice["amount_minor"] < 2**63
            or not isinstance(invoice["currency"],str) or not re.fullmatch("[A-Z]{3}",invoice["currency"])
            or not isinstance(invoice["number"],str) or not re.fullmatch("[a-zA-Z0-9_-]{1,80}",invoice["number"])):
        raise ValueError("invalid paid invoice")
    row = db.execute("""INSERT INTO at_invoices(workspace,number,plan,amount_minor,currency)
        VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING number""",
        (workspace,invoice["number"],plan,invoice["amount_minor"],invoice["currency"])).fetchone()
    if not row:
        raise Forbidden("invoice already recorded")
    notify(db,workspace,"Payment received for invoice "+invoice["number"]+".")


def customer(db, w, identity):
    """Billing access survives paid expiry. Suspension still takes precedence."""
    actor,tenant,roles = identity
    if tenant != w or "admin" not in roles:
        raise Forbidden()
    row = db.execute("""SELECT s.workspace,organization,customer_name,plan,license_revision,
        license_until,trial_until,trial_until>now() AND license_revision=0 AND plan='starter' AS trial_active
        FROM at_spaces s JOIN at_members m USING(workspace)
        WHERE workspace=%s AND actor=%s AND 'admin'=ANY(roles) AND enabled
        FOR UPDATE OF s FOR SHARE OF m""",(w,actor)).fetchone()
    if not row:
        raise Forbidden()
    return row


def trial_days():
    days = int(os.getenv("AITRUST_TRIAL_DAYS","0"))
    if not 0 <= days <= 90:
        raise ValueError("trial must be between 0 and 90 days")
    return days


def eligible(row):
    return row["plan"] == "starter" and not row["license_revision"] and row["trial_until"] is None


def portal(store,w,identity):
    with store.connect() as db:
        row = customer(db,w,identity)
        row["trial_days"] = trial_days() if eligible(row) else 0
        row["checkout"] = all(os.getenv("AITRUST_"+name) for name in
                              ("CHECKOUT_URL","CHECKOUT_TOKEN","CHECKOUT_ORIGIN"))
        row["invoices"] = db.execute("""SELECT number,plan,amount_minor::text,currency,created
            FROM at_invoices WHERE workspace=%s ORDER BY created DESC LIMIT 50""",(w,)).fetchall()
        row["notices"] = db.execute("""SELECT id,message,created,seen FROM at_notices
            WHERE workspace=%s ORDER BY id DESC LIMIT 30""",(w,)).fetchall()
        return row


def start_trial(store,w,identity):
    days = trial_days()
    with store.connect() as db:
        row = customer(db,w,identity)
        if not days or not eligible(row):
            raise Forbidden()
        result = db.execute("""UPDATE at_spaces SET trial_until=now()+%s*interval '1 day',
            version=version+1 WHERE workspace=%s RETURNING trial_until""",(days,w)).fetchone()
        notify(db,w,"Professional trial started. Your workspace returns to Community automatically.")
        store.log(db,w,identity[0],"trial",days)
        return result


def checkout(store,w,identity,plan):
    with store.connect() as db:
        row = customer(db,w,identity)
        payload = dict(workspace=w,organization=row["organization"],plan=plan,
                       revision=row["license_revision"])
    endpoint = os.getenv("AITRUST_CHECKOUT_URL")
    origin = os.getenv("AITRUST_CHECKOUT_ORIGIN","")
    token = os.getenv("AITRUST_CHECKOUT_TOKEN","").strip()
    if not endpoint or not token or not re.fullmatch(r"https://[a-zA-Z0-9.-]+",origin):
        raise Unavailable("checkout disabled")
    validate_url(endpoint)
    result = exchange(endpoint,5,payload,{"Authorization":"Bearer "+token,
        "Idempotency-Key":f"{w}:{plan}:{payload['revision']}"})
    url = result.get("url") if isinstance(result,dict) else None
    if (not isinstance(url,str) or not url.startswith(origin+"/") or len(url)>4096
            or not url.isascii() or any(ord(c)<33 or ord(c)==127 or c=="\\" for c in url)
            or urlsplit(url).fragment):
        raise Unavailable("untrusted checkout")
    return {"url":url}


def summary(store):
    with store.connect() as db:
        return {
            "customers":db.execute("""SELECT workspace,customer_name,plan,enabled,license_until,
                trial_until FROM at_spaces ORDER BY workspace""").fetchall(),
            "gross_payments":db.execute("""SELECT currency,sum(amount_minor)::text AS amount_minor,
                count(*) AS invoices FROM at_invoices GROUP BY currency ORDER BY currency""").fetchall(),
            "usage":db.execute("""SELECT workspace,sum(requests) AS requests,sum(tokens) AS tokens
                FROM at_daily WHERE day >= (now() AT TIME ZONE 'UTC')::date - 29
                GROUP BY workspace ORDER BY workspace""").fetchall()}
