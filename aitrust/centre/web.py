"""Read-only single-report viewer for a trusted local operator."""
import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware


def application(path, root=Path("dashboard")):
    report = json.loads(path.read_text(encoding="utf8"))
    if report.get("schema") != 1 or "areas" not in report:
        raise ValueError("expected a Trust Centre report")
    assets = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css",
              "/react.js": "node_modules/react/umd/react.production.min.js",
              "/dom.js": "node_modules/react-dom/umd/react-dom.production.min.js"}
    if not all((root / asset).is_file() for asset in assets.values()):
        raise ValueError("run npm install --prefix dashboard --ignore-scripts from the repository")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def protect(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/report.json")
    def snapshot():
        return report

    def asset_handler(filename):
        def serve():
            return FileResponse(root / filename)
        return serve

    for route, asset in assets.items():
        app.add_api_route(route, asset_handler(asset))
    return app
