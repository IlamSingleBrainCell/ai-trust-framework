"""Loopback-only, offline developer playground with no workspace credentials."""
import argparse
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import Engine, Registry, load
from .http_contract import questions
from .plugins import Catalog

FIXTURES = [
    {"id":"delivery","text":"Standard shipping takes three business days."},
    {"id":"returns","text":"Returns are accepted within 14 days with a receipt."},
    {"id":"support","text":"Support is available Monday through Friday."},
]


def application(manifest=Path("config/developer.json")):
    root = Path("developer")
    registry = Registry()
    catalog = Catalog(registry, json.loads(manifest.read_text()))
    cfg = catalog.configure(load())
    if (cfg["model"]["provider"] != "extractive" or cfg["security"]["enabled"]
            or cfg["telemetry"]["enabled"] or cfg["retrieval"]["provider"] not in ("keyword","jaccard")
            or cfg["modules"]["gateway"] != "direct"):
        raise ValueError("sandbox requires local defaults")
    cfg["policy"]["tools"] = []
    cfg["knowledge"]["memory"] = "off"
    app = FastAPI(title="AI Trust Sandbox",version="2.3.0",docs_url=None,redoc_url=None,
                  description="Use workspace sandbox. Local sample data only. No credentials.")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1","localhost"])

    @app.middleware("http")
    async def protect(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        return response

    def invoke(workspace,request,body):
        if workspace != "sandbox":
            raise HTTPException(404,"sandbox only")
        if "authorization" in request.headers or "tool" in body:
            raise HTTPException(403,"no credentials or tools in sandbox")
        # Fresh local state for each request. No file reader, audit sink or model network.
        engine = Engine(cfg,registry)
        engine.adapters = dict(engine.adapters, data=lambda _: FIXTURES, storage=lambda *_: None)
        return engine.run(body["question"])

    questions(app,invoke,authenticated=False)

    @app.get("/plugins")
    def plugins():
        return {"selected":catalog.selected,"plugins":list(catalog.entries.values())}

    def asset(path):
        def serve():
            if not path.is_file():
                raise HTTPException(503,"run npm install --prefix developer --ignore-scripts")
            return FileResponse(path)
        return serve

    for route,file in {"/":"index.html","/portal.js":"portal.js","/portal.css":"portal.css",
                       "/docs":"swagger.html","/swagger.js":"swagger.js",
                       "/swagger-ui.css":"node_modules/swagger-ui-dist/swagger-ui.css",
                       "/swagger-ui-bundle.js":"node_modules/swagger-ui-dist/swagger-ui-bundle.js"}.items():
        app.add_api_route(route,asset(root/file),include_in_schema=False)
    app.add_api_route("/client.js",asset(Path("sdk/typescript/index.js")),include_in_schema=False)
    return app


if __name__ == "__main__":
    import uvicorn
    parser = argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8092)
    parser.add_argument("--plugins",type=Path,default=Path("config/developer.json"))
    args = parser.parse_args()
    uvicorn.run(application(args.plugins),host="127.0.0.1",port=args.port)
