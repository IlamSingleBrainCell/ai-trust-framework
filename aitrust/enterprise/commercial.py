"""Verified subscription grants, metering and workspace evidence."""
import json
import os
import re
from datetime import date
from urllib.parse import urlsplit
from urllib.request import Request, ProxyHandler, build_opener

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key

from .customers import notify, receipt
from ..security import Forbidden, Unauthorized
from ..security.services import NoRedirect, validate_url

EDITIONS = {"starter":"Community", "team":"Professional", "enterprise":"Enterprise"}


def settings(issuer):
    name = os.getenv("AITRUST_BRAND","AI Trust").strip()
    accent = os.getenv("AITRUST_ACCENT","#126659")
    if not 1 <= len(name) <= 60 or not re.fullmatch("#[0-9a-fA-F]{6}",accent):
        raise ValueError("invalid brand or accent")
    config = {"name":name,"accent":accent,"onboarding":os.getenv("AITRUST_ONBOARDING") == "1"}
    client = os.getenv("AITRUST_OIDC_CLIENT_ID")
    if client:
        validate_url(issuer)
        config["oidc"] = {"authority":issuer, "client_id":client,
                          "scope":os.getenv("AITRUST_OIDC_SCOPE","openid profile")}
    return config


def connect_origin(config):
    if "oidc" not in config:
        return ""
    uri = urlsplit(config["oidc"]["authority"])
    return f" {uri.scheme}://{uri.netloc}"


def verify_grant(token, access_key):
    """Only a billing authority can issue grants. Access tokens cannot grant editions."""
    try:
        public = load_pem_public_key(os.environ["AITRUST_LICENSE_PUBLIC_KEY"].encode())
        if not isinstance(public, RSAPublicKey) or public.key_size < 2048:
            raise ValueError
        if not os.environ["AITRUST_LICENSE_ISSUER"].strip() or public.public_numbers() == access_key.public_numbers():
            raise ValueError
        if jwt.get_unverified_header(token).get("typ") != "aitrust-license+jwt":
            raise ValueError
        claims = jwt.decode(token, public, algorithms=["RS256"], audience="aitrust-subscriptions",
                            issuer=os.environ["AITRUST_LICENSE_ISSUER"],
                            options={"require":["sub","org","iat","exp","revision","plan","jti"]})
        if (not all(type(claims[k]) is int for k in ("revision","iat","exp"))
                or not 0 < claims["revision"] < 2**63 or claims["exp"] > 253402300799
                or not all(isinstance(claims[k],str) and 0 < len(claims[k]) <= 128
                           for k in ("org","sub","jti","plan")) or claims["plan"] not in EDITIONS):
            raise ValueError
        return claims
    except (ValueError, TypeError, KeyError, jwt.PyJWTError, OverflowError):
        raise Unauthorized("invalid license") from None


def subscribe(store, token, access_key):
    grant = verify_grant(token, access_key)
    w, revision, plan = grant["sub"],grant["revision"],grant["plan"]
    with store.connect() as db:
        row = db.execute("""SELECT license_revision,license_id,license_until<=now() AS expired
                          FROM at_spaces WHERE workspace=%s AND organization=%s FOR UPDATE""",
                         (w,grant["org"])).fetchone()
        if row is None:
            raise Forbidden("unknown subscription")
        if revision == row["license_revision"] and row["license_id"] == grant["jti"]:
            return {"status":"duplicate"}
        if revision <= row["license_revision"]:
            raise Forbidden("stale subscription")
        until = None if plan == "starter" else grant["exp"]
        db.execute("""UPDATE at_spaces SET license_revision=%s,license_id=%s,plan=%s,
                      license_until=to_timestamp(%s::double precision),version=version+1
                      WHERE workspace=%s""", (revision,grant["jti"],plan,until,w))
        if plan == "starter" or row["expired"]:
            db.execute("UPDATE at_keys SET revoked=true WHERE workspace=%s",(w,))
        if "invoice" in grant:
            receipt(db,w,plan,grant["invoice"])
        notify(db,w,"Subscription updated to "+EDITIONS[plan]+".")
        store.log(db,w,"billing","subscription",{"revision":revision,"plan":plan})
        return {"status":"applied","edition":EDITIONS[plan]}


def meter(store, workspace, day, *, send=False):
    """A provider must deduplicate the same Idempotency-Key on retry."""
    parsed = date.fromisoformat(day)
    with store.connect() as db:
        row = db.execute("""SELECT requests,reported_at FROM at_daily WHERE workspace=%s AND day=%s
                          AND day<(now() AT TIME ZONE 'UTC')::date FOR UPDATE""",
                         (workspace,parsed)).fetchone()
        if not row:
            raise ValueError("only completed UTC days with activity can be reported")
        body = {"workspace":workspace,"day":parsed.isoformat(),"requests":row["requests"]}
        if row["reported_at"]:
            return dict(body,status="already sent")
        if not send:
            return dict(body,status="preview")
        url = os.environ["AITRUST_METER_URL"]
        validate_url(url)
        key = os.environ["AITRUST_METER_TOKEN"]
        if not key.strip():
            raise ValueError("missing meter token")
        headers = {"Content-Type":"application/json", "Authorization":"Bearer "+key,
                   "Idempotency-Key":f"requests-{workspace}-{parsed.isoformat()}"}
        req = Request(url,json.dumps(body).encode(),headers)
        with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=5) as response:
            if response.status not in (200,201,204):
                raise ValueError("meter receipt not confirmed")
        db.execute("UPDATE at_daily SET reported_at=now() WHERE workspace=%s AND day=%s",(workspace,parsed))
        store.log(db,workspace,"platform","metered",body)
        return dict(body,status="sent")


def evidence(store,w,actor,fingerprint):
    """Allowlist operational fields. Exclude bodies, token material and knowledge."""
    with store.connect() as db:
        store.require_admin(db,w,actor)
        events = db.execute("""SELECT created,event->>'action' AS action,event->>'status' AS status,
                              event->>'actor' AS actor,event->>'trace' AS trace FROM at_history
                              WHERE workspace=%s ORDER BY created DESC LIMIT 1001""",(w,)).fetchall()
        scores = db.execute("""SELECT created,result FROM at_scores WHERE workspace=%s AND fingerprint=%s
                              ORDER BY created DESC LIMIT 10""",(w,fingerprint)).fetchall()
        usage = db.execute("""SELECT day,requests,tokens,unknowns,micros::text AS charged_micros,reported_at
                             FROM at_daily WHERE workspace=%s ORDER BY day DESC LIMIT 31""",(w,)).fetchall()
        store.log(db,w,actor,"export","evidence")
        return {"schema":1,"workspace":w,"fingerprint":fingerprint,"events":events[:1000],
                "events_truncated":len(events)>1000,"scores":scores,"usage":usage}
