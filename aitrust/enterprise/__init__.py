"""Opt-in multi-workspace FastAPI service."""
from pathlib import Path
from . import customers, market, builder
from .commercial import settings,connect_origin,subscribe,evidence
from fastapi.encoders import jsonable_encoder
from ..knowledge import identifier
from typing import Literal
from ..http_contract import questions
from fastapi import Depends
from fastapi.security import HTTPBearer

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict

from ..assurance import profile
from ..security import Forbidden, Unauthorized, Unavailable, ROLES
from .runtime import Runtime
from .store import Store, Quota, actor_id, key_digest


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str | None = None


class Membership(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    subject: str
    roles: list[str]


def application(cfg, store=None, root=Path("dashboard")):
    store = store or Store()
    runtime = Runtime(cfg,store)
    app = FastAPI(title="AI Trust Enterprise", version="2.4.0", docs_url=None, redoc_url=None)
    app.state.runtime = runtime
    console = settings(cfg["security"]["issuer"])

    def error(status):
        async def handle(request, exc):
            return JSONResponse({"error":status}, status_code=status)
        return handle

    for exc,status in [(Forbidden,403),(Unauthorized,401),(Quota,429),(Unavailable,503),
                       (psycopg.Error,503),(ValueError,400),(KeyError,400),(RequestValidationError,400)]:
        app.add_exception_handler(exc,error(status))

    @app.middleware("http")
    async def headers(request, next_handler):
        response = await next_handler(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
        response.headers["Content-Security-Policy"] += "; connect-src 'self'" + connect_origin(console)
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def principal(request, w, action):
        header = request.headers.get("Authorization","")
        if not header.startswith("Bearer "):
            raise Unauthorized()
        token = header[7:]
        identity = (None,w,key_digest(token)) if token.startswith("atk_") else runtime.auth.identity(token)
        return store.authorize(w, identity, ROLES.get(action,"admin"), action)

    @app.get("/livez")
    def live():
        return {"status":"live"}

    @app.get("/readyz")
    def ready():
        with store.connect() as db:
            db.execute("SELECT 1 FROM at_spaces LIMIT 1")
        return {"status":"ready"}

    protected = [Depends(HTTPBearer(auto_error=False))]

    builder.routes(app,runtime,principal,protected)

    @app.get("/console-settings")
    def configuration():
        return console

    @app.post("/onboard",dependencies=protected,status_code=201)
    def onboard(request: Request, registration: Registration | None = None):
        name = registration.name if registration else None
        if not console["onboarding"]:
            raise Forbidden()
        header = request.headers.get("Authorization","")
        if not header.startswith("Bearer "):
            raise Unauthorized()
        actor,w,roles = runtime.auth.identity(header[7:])
        if not {"admin","provision"} <= set(roles):
            raise Forbidden()
        identifier(w)
        if name is not None and (not name.strip() or len(name)>80 or not name.isprintable()):
            raise ValueError("invalid customer name")
        try:
            store.create(actor,w,"starter",actor,
                         [{"id":"welcome","text":"Welcome to your workspace."}],onboard=True,customer_name=name)
        except psycopg.errors.UniqueViolation:
            return JSONResponse({"error":409},status_code=409)
        return {"workspace":w,"edition":"Community"}

    def billing_identity(request):
        header = request.headers.get("Authorization","")
        if not header.startswith("Bearer "):
            raise Unauthorized()
        return runtime.auth.identity(header[7:])

    @app.get("/customer/{workspace}",dependencies=protected)
    def account(workspace: str, request: Request):
        return customers.portal(store,workspace,billing_identity(request))

    @app.post("/customer/{workspace}/trial",dependencies=protected)
    def trial(workspace: str, request: Request):
        return customers.start_trial(store,workspace,billing_identity(request))

    @app.post("/customer/{workspace}/checkout/{plan}",dependencies=protected)
    def checkout(workspace: str, plan: Literal["team","enterprise"], request: Request):
        return customers.checkout(store,workspace,billing_identity(request),plan)

    @app.post("/customer/{workspace}/read/{notice}",dependencies=protected)
    def read(workspace: str, notice: int, request: Request):
        with store.connect() as db:
            customers.customer(db,workspace,billing_identity(request))
            db.execute("UPDATE at_notices SET seen=true WHERE workspace=%s AND id=%s",(workspace,notice))
        return {"ok":True}

    @app.post("/subscriptions",dependencies=protected)
    def subscription(request: Request):
        header = request.headers.get("Authorization","")
        if not header.startswith("Bearer "):
            raise Unauthorized()
        return subscribe(store,header[7:],runtime.auth.key)

    @app.get("/admin/{workspace}/evidence",dependencies=protected)
    def download(workspace: str, request: Request):
        identity,policy = principal(request,workspace,"evidence")
        fingerprint = profile(runtime.engine(policy))["fingerprint"]
        data = evidence(store,workspace,identity[0],fingerprint)
        return JSONResponse(jsonable_encoder(data),headers={
            "Content-Disposition":'attachment; filename="workspace-evidence.json"'})

    @app.get("/admin/{workspace}",dependencies=protected)
    def overview(workspace: str, request: Request):
        identity, policy = principal(request,workspace,"overview")
        result = store.overview(workspace,profile(runtime.engine(policy))["fingerprint"])
        result["actor"] = identity[0]
        return result

    @app.get("/admin/{workspace}/plugins",dependencies=protected)
    def listings(workspace: str,request: Request):
        identity,_ = principal(request,workspace,"plugins")
        return market.listing(store,cfg,workspace,identity[0])

    @app.post("/admin/{workspace}/plugins/{operation}/{ref}",dependencies=protected)
    def install(workspace: str,operation: Literal["install","remove"],ref: str,request: Request):
        identity,_ = principal(request,workspace,"plugins")
        return market.change(store,cfg,workspace,identity[0],operation,ref)

    @app.put("/admin/{workspace}/members",dependencies=protected)
    def members(workspace: str, request: Request, body: Membership):
        identity,_ = principal(request,workspace,"members")
        target = actor_id(cfg["security"]["issuer"],body.subject)
        store.member(workspace,identity[0],target,body.roles)
        return {"actor":target}

    @app.delete("/admin/{workspace}/members/{target}",dependencies=protected)
    def remove(workspace: str, target: str, request: Request):
        identity,_ = principal(request,workspace,"members")
        if len(target) != 64 or any(c not in "0123456789abcdef" for c in target):
            raise ValueError("invalid member")
        store.member(workspace,identity[0],target,[])
        return {"removed":target}

    @app.post("/admin/{workspace}/keys/{operation}",dependencies=protected)
    def keys(workspace: str, operation: Literal["issue","rotate","revoke"], request: Request, key_id: str | None = None):
        identity,_ = principal(request,workspace,"keys")
        return store.key(workspace,identity[0],operation,key_id)

    def execute(workspace, action, request, body):
        if action not in ("ask","start","approve","reject","status"):
            raise ValueError("unknown action")
        kind = "tool" if action == "ask" and body.get("tool") is not None else action
        if action in ("ask","start") and not isinstance(body.get("question"),str):
            raise ValueError("missing question")
        identity, policy = principal(request,workspace,kind)
        engine = runtime.engine(policy)
        with engine.ops.parent(request.headers.get("traceparent")):
            result = engine.security._request(lambda: identity,action,body)
        return result

    questions(app, lambda w, request, body: execute(w,"ask",request,body), authenticated=True)

    @app.post("/v1/{workspace}/{action}", dependencies=protected)
    def workflow(workspace: str, action: Literal["start","approve","reject","status"], request: Request, body: dict):
        """Start with question, inspect with run_id, or decide with run_id and approval_id."""
        result = execute(workspace,action,request,body)
        return JSONResponse(result,status_code=503 if result["status"] == "error" else 200)

    def asset(path):
        def serve():
            return FileResponse(root/path)
        return serve

    for route,path in {"/":"admin.html","/admin.js":"admin.js","/style.css":"style.css",
                       "/oidc.js":"node_modules/oidc-client-ts/dist/browser/oidc-client-ts.min.js",
                       "/shell.js":"admin.shell.js","/shell.css":"admin.shell.css",
                       "/builder.js":"admin.builder.js","/admin.css":"admin.css","/react.js":"node_modules/react/umd/react.production.min.js",
                       "/dom.js":"node_modules/react-dom/umd/react-dom.production.min.js"}.items():
        app.add_api_route(route,asset(path),include_in_schema=False)
    return app
