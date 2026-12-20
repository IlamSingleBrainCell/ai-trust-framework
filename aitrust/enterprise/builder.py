"""Workspace revision store and release gate for the visual builder."""
import json
from pathlib import Path

from psycopg.types.json import Jsonb
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from ..builder import Application
from ..centre import validate
from ..security import Forbidden


SCHEMA = """
CREATE TABLE IF NOT EXISTS at_apps(
    workspace text REFERENCES at_spaces, revision integer NOT NULL,
    spec jsonb NOT NULL, created timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(workspace,revision));
ALTER TABLE at_spaces ADD COLUMN IF NOT EXISTS live_app integer;
ALTER TABLE at_spaces ADD COLUMN IF NOT EXISTS app_generation integer NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS at_scores_match ON at_scores(workspace,fingerprint,created DESC);
"""


class Save(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    parent: int = Field(ge=0,le=2147483646)
    spec: dict


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    question: str = Field(min_length=1,max_length=1200)


class Release(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    generation: int = Field(ge=0)
    revision: int = Field(ge=0,le=2147483647)


def entitled(policy):
    if not policy["workflows"]:
        raise Forbidden("workflows required")


def revision(db,base,number):
    w = base.cfg["knowledge"]["tenant"]
    row = db.execute("SELECT spec FROM at_apps WHERE workspace=%s AND revision=%s",
                     (w,number)).fetchone()
    if not row:
        raise HTTPException(404,"Unknown revision")
    return Application(base,row["spec"],number)


def report(db,w,candidate):
    row = db.execute("""SELECT result FROM at_scores WHERE workspace=%s AND fingerprint=%s
                      ORDER BY created DESC LIMIT 1""",(w,candidate.fingerprint)).fetchone()
    return row["result"] if row else None


def approved(db,w,candidate):
    latest = report(db,w,candidate)
    if not latest or latest.get("ready") is not True or latest.get("demo") is not False:
        raise Forbidden("revision requires approval")


def routes(app, runtime, principal, protected):
    store = runtime.store
    prefix = "/admin/{workspace}/builder"

    def access(request,w,db):
        identity,_ = principal(request,w,"builder")
        policy = store.require_admin(db,w,identity[0])
        entitled(policy)
        return identity, runtime.engine(policy)

    @app.get(prefix,dependencies=protected)
    def studio(workspace: str, request: Request):
        with store.connect() as db:
            _,base = access(request,workspace,db)
            state = db.execute("SELECT live_app,app_generation FROM at_spaces WHERE workspace=%s",
                               (workspace,)).fetchone()
            history = db.execute("""SELECT revision,created,spec->>'name' AS name FROM at_apps
                                  WHERE workspace=%s ORDER BY revision DESC""",(workspace,)).fetchall()
            cfg = base.cfg
            workflow = cfg["workflow"]
            if not workflow["plan"] or workflow["definition"].get("connectors"):
                raise Forbidden("requires a local workflow")
            docs = base.adapters["data"](cfg["retrieval"]["source"])
            return dict(state,history=history,sources=[d["id"] for d in docs],
                        limit=cfg["retrieval"]["top_k"],managed=bool(base.router),
                        plugins=list(cfg["enterprise"].get("plugins",{})),
                        max_steps=min(workflow["max_steps"],8),compose="compose" in workflow["allowed"],
                        agents=[s["agent"] for s in workflow["definition"]["steps"]])

    @app.post(prefix,dependencies=protected,status_code=201)
    def save(workspace: str, request: Request, body: Save):
        with store.connect() as db:
            identity,base = access(request,workspace,db)
            latest = db.execute("SELECT coalesce(max(revision),0) AS n FROM at_apps WHERE workspace=%s",
                                (workspace,)).fetchone()["n"]
            if latest!=body.parent:
                raise HTTPException(409,"A newer revision exists")
            number = latest+1
            Application(base,body.spec,number)
            db.execute("INSERT INTO at_apps(workspace,revision,spec) VALUES(%s,%s,%s)",
                       (workspace,number,Jsonb(body.spec)))
            store.log(db,workspace,identity[0],"app_saved",number)
            return {"revision":number}

    @app.get(prefix+"/{number}",dependencies=protected)
    def inspect(workspace: str, number: int, request: Request):
        with store.connect() as db:
            _,base = access(request,workspace,db)
            item = revision(db,base,number)
            return dict(spec=item.spec,fingerprint=item.fingerprint,report=report(db,workspace,item))

    @app.post(prefix+"/{number}/preview",dependencies=protected)
    def preview(workspace: str, number: int, request: Request, body: Question):
        identity,policy = principal(request,workspace,"preview")
        entitled(policy)
        base = runtime.engine(policy)
        if base.router and "operator" not in identity[2]:
            raise Forbidden("managed previews require operator access")
        with store.connect() as db:
            item = revision(db,base,number)
        return base.security._request(lambda:identity,"preview",body.model_dump(),handler=item.run)

    @app.post(prefix+"/{number}/check",dependencies=protected)
    def checks(workspace: str, number: int, request: Request):
        identity,policy = principal(request,workspace,"preview")
        entitled(policy)
        base = runtime.engine(policy)
        if base.router:
            raise Forbidden("run managed suites from the operator CLI")
        with store.connect() as db:
            item = revision(db,base,number)
        def run(question):
            suite = json.loads(Path("trust/suite.json").read_text(encoding="utf8"))
            result = validate(item,suite,f"demo-r{number}")
            return dict(status="checked",**result)
        return base.security._request(lambda:identity,"preview",{"question":""},handler=run)

    @app.post(prefix+"/release",dependencies=protected)
    def release(workspace: str, request: Request, body: Release):
        with store.connect() as db:
            identity,base = access(request,workspace,db)
            if body.revision:
                approved(db,workspace,revision(db,base,body.revision))
            row = db.execute("""UPDATE at_spaces SET live_app=%s,app_generation=app_generation+1
                                WHERE workspace=%s AND app_generation=%s RETURNING app_generation""",
                             (body.revision or None,workspace,body.generation)).fetchone()
            if not row:
                raise HTTPException(409,"Publication changed")
            store.log(db,workspace,identity[0],"app_release",body.revision)
            return row

    @app.post("/v1/{workspace}/application/run",dependencies=protected)
    def execute(workspace: str, request: Request, body: Question):
        identity,policy = principal(request,workspace,"start")
        base = runtime.engine(policy)
        with store.connect() as db:
            live = db.execute("SELECT live_app FROM at_spaces WHERE workspace=%s",
                              (workspace,)).fetchone()["live_app"]
            if not live:
                raise HTTPException(404,"No published application")
            item = revision(db,base,live)
            approved(db,workspace,item)
        result = base.security._request(lambda:identity,"start",body.model_dump(),handler=item.run)
        return dict(result,revision=live)
