from .security import Forbidden, Unauthorized, Unavailable
import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def server(engine):
    cfg = engine.cfg["server"]
    token = os.environ.get(cfg["token_env"], "")
    secure = engine.cfg["security"]["enabled"]
    routes = {"/v1/ask": "ask"}
    if secure and engine.cfg["workflow"]["plan"]:
        for action in ("start", "status", "approve", "reject"):
            routes["/v1/workflow/" + action] = action
    if not secure and (not token.isascii() or len(token.strip()) < 24):
        raise ValueError("set a strong API token of at least 24 ASCII characters")
    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def log_message(self, *args):
            pass

        def reply(self, code, payload):
            body = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/livez":
                return self.reply(200, {"status": "live"})
            if self.path != "/readyz":
                return self.reply(404, {})
            try:
                engine.adapters["infrastructure"](engine.cfg)
                with engine.cfg["retrieval"]["source"].open("rb") as source:
                    if not source.read(1):
                        raise ValueError("empty source")
            except Exception:
                return self.reply(503, {"status": "unavailable"})
            self.reply(200, {"status": "ready"})

        def do_POST(self):
            with engine.ops.parent(self.headers.get("traceparent")):
                self.post()

        def post(self):
            if self.path not in routes:
                return self.reply(404, {})
            auth = self.headers.get("Authorization", "")
            if not secure and not hmac.compare_digest(auth.encode(), ("Bearer " + token).encode()):
                return self.reply(401, {})
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if not 0 < n <= 16384:
                    return self.reply(413, {})
                body = json.loads(self.rfile.read(n))
                if not isinstance(body, dict):
                    return self.reply(400, {})
                if secure:
                    bearer = auth[7:] if auth.startswith("Bearer ") else ""
                    result = engine.security.request(bearer, routes[self.path], body)
                elif set(body) - {"question", "tool"}:
                    return self.reply(400, {})
                else:
                    result = engine.run(body["question"], body.get("tool"))
            except Unauthorized:
                return self.reply(401, {})
            except Forbidden:
                return self.reply(403, {})
            except Unavailable:
                return self.reply(503, {})
            except (ValueError, KeyError, TypeError):
                return self.reply(400, {})
            except OSError:
                return self.reply(503, {})
            except Exception:
                return self.reply(503, {})
            self.reply(503 if result["status"] == "error" else 200, result)
    return ThreadingHTTPServer((cfg["host"], cfg["port"]), Handler)
