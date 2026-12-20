import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer


def server(engine):
    cfg = engine.cfg["server"]
    token = os.environ.get(cfg["token_env"], "")
    if not token.isascii() or len(token.strip()) < 24:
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

        def do_POST(self):
            if self.path != "/v1/ask":
                return self.reply(404, {})
            auth = self.headers.get("Authorization", "")
            if not hmac.compare_digest(auth.encode(), ("Bearer " + token).encode()):
                return self.reply(401, {})
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if not 0 < n <= 16384:
                    return self.reply(413, {})
                body = json.loads(self.rfile.read(n))
                if not isinstance(body, dict) or set(body) - {"question", "tool"}:
                    return self.reply(400, {})
                result = engine.run(body["question"], body.get("tool"))
            except (ValueError, KeyError, TypeError):
                return self.reply(400, {})
            except OSError:
                return self.reply(503, {})
            self.reply(503 if result["status"] == "error" else 200, result)
    return HTTPServer((cfg["host"], cfg["port"]), Handler)
