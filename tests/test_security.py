import base64
import importlib.util
import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from aitrust import Engine, Workflow, load
from aitrust.api import server
from aitrust.security import Forbidden, Unauthorized, Unavailable
from aitrust.security.services import exchange, redact, validate_url


class Services(unittest.TestCase):
    def test_transport(self):
        for url in ("http://example.org", "https://user@example.org", "https://host/?token=x"):
            with self.assertRaises(ValueError):
                validate_url(url)

    def test_analyzer(self):
        cfg = load("config/secure.toml")["security"]
        cfg["presidio_url"] = "https://analyzer.invalid/analyze"
        with patch("aitrust.security.services.exchange") as client:
            client.return_value = [{"start": 2, "end": 6}, {"start": 0, "end": 4}]
            self.assertEqual(redact(cfg, "secret here"), "[REDACTED] here")
            for bad in (None, {}, [1], [{"start": -1, "end": 4}], [{"start": 0, "end": 50}]):
                client.return_value = bad
                with self.assertRaises(Unavailable):
                    redact(cfg, "secret")


@unittest.skipUnless(importlib.util.find_spec("jwt") and importlib.util.find_spec("cryptography"),
                     "install security extra")
class Secure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        cls.jwt = jwt
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.pem = cls.key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.cfg = load("config/secure.toml")
        self.cfg["operations"]["audit"] = self.audit = root / "audit"
        self.cfg["workflow"]["journal"] = self.db = root / "journal"
        self.cfg["server"]["port"] = 0
        self.cfg["security"].update(issuer="https://test.invalid/", audience="test")
        self.secret = base64.b64encode(os.urandom(32)).decode()
        env = patch.dict(os.environ, AITRUST_PUBLIC_KEY=self.pem, AITRUST_CHECKPOINT_KEY=self.secret)
        env.start()
        self.addCleanup(env.stop)
        self.engine = Engine(self.cfg)
        self.request = self.engine.security.request

    def token(self, typ="at+jwt", **changes):
        now = int(time.time())
        claims = dict(iss="https://test.invalid/", aud="test", sub="Alice", roles=["user"],
                      tenant="demo", iat=now, exp=now+90)
        claims.update(changes)
        return self.jwt.encode(claims, self.key, algorithm="RS256", headers={"typ": typ})

    def serve(self, app):
        thread = threading.Thread(target=app.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        self.addCleanup(app.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(app.shutdown)
        return app.server_port

    def test_cli_identity(self):
        import io
        from aitrust.__main__ import main
        os.environ["AITRUST_ACCESS_TOKEN"] = self.token(roles=["operator"])
        args = ["aitrust", "workflow", "start", "shipping"]
        with patch("aitrust.__main__.load", return_value=self.cfg), patch("sys.stdout", io.StringIO()) as out:
            with patch("sys.argv", args):
                self.assertEqual(main(), 0)
                self.assertEqual(json.loads(out.getvalue())["status"], "completed")
            with patch("sys.argv", args + ["--actor", "spoof"]), patch("sys.stderr", io.StringIO()):
                with self.assertRaises(SystemExit):
                    main()

    def test_analyzer_failure_prevents_model_call(self):
        self.cfg["security"]["presidio_url"] = "https://analyzer.invalid/analyze"
        with patch("aitrust.security.services.exchange", side_effect=Unavailable()), \
                patch.object(self.engine, "retrieve") as retrieve:
            result = self.request(self.token(), "ask", {"question":"shipping"})
            self.assertEqual(result["status"], "error")
            retrieve.assert_not_called()

    def test_http(self):
        port = self.serve(server(self.engine))
        def post(path, token, **body):
            with closing(HTTPConnection("127.0.0.1", port, timeout=3)) as client:
                client.request("POST", "/v1/"+path, json.dumps(body), {"Authorization": "Bearer "+token})
                response = client.getresponse()
                return response.status, json.loads(response.read())
        self.assertEqual(post("ask", "invalid", question="shipping")[0], 401)
        self.assertEqual(post("ask", self.token(), question="shipping")[0], 200)
        self.assertEqual(post("ask", self.token(), question="shipping", tool="lookup")[0], 403)
        op = self.token(roles=["operator"])
        self.assertEqual(post("workflow/start", op, question="shipping", actor="admin")[0], 400)
        code, run = post("workflow/start", op, question="shipping")
        self.assertEqual((code, run["status"]), (200, "completed"))
        self.assertEqual(post("workflow/status", op, run_id=run["id"])[0], 403)
        self.assertEqual(post("workflow/status", self.token(roles=["reviewer"]), run_id=run["id"])[1], run)

    def test_token_checks(self):
        for changes in ({"typ":"JWT"}, {"iss":"other"}, {"aud":"other"}, {"exp":1},
                        {"sub":""}, {"roles":"user"}, {"iat":int(time.time())+600}):
            with self.assertRaises(Unauthorized):
                self.request(self.token(**changes), "ask", {"question":"shipping"})
        with self.assertRaises(Forbidden):
            self.request(self.token(tenant="other"), "ask", {"question":"shipping"})
        self.assertEqual(self.engine.requests, 0)

    def test_approval(self):
        cfg = self.cfg["workflow"]
        cfg["allowed"].append("notify")
        cfg["definition"]["connectors"] = {"notify":{"kind":"webhook", "endpoint":"https://example.invalid/send"}}
        cfg["definition"]["steps"].append({"id":"sent", "agent":"notify", "inputs":["question"]})
        token = self.token(roles=["operator", "reviewer"])
        run = self.request(token, "start", {"question":"shipping alice@example.org"})
        body = {"run_id":run["id"], "approval_id":run["approval"]["id"]}
        self.assertEqual(run["approval"]["payload"], "shipping [REDACTED]")
        with patch("aitrust.agents.invoke", return_value="bob@example.org") as send:
            with self.assertRaises(ValueError):
                self.request(token, "approve", body)
            send.assert_not_called()
            result = self.request(self.token(sub="Bob", roles=["reviewer"]), "approve", body)
            self.assertEqual(result["answer"], "[REDACTED]")
            send.assert_called_once()
        log = self.audit.read_text()
        for value in ("shipping", "Alice", "example.org", token, self.secret):
            self.assertNotIn(value, log)
        self.assertIn('"authorized"', log)

    def test_encrypted_checkpoint(self):
        run = self.request(self.token(roles=["operator"]), "start", {"question":"shipping"})
        self.assertNotIn(b"shipping", self.db.read_bytes())
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE runs SET revision=revision+1")
        with self.assertRaisesRegex(ValueError, "authentication failed"):
            Workflow(self.engine).status(run["id"])

    def test_no_key(self):
        os.environ["AITRUST_CHECKPOINT_KEY"] = "short"
        with self.assertRaises(Unavailable):
            Engine(self.cfg)

    def test_guardrails(self):
        token = self.token()
        self.assertEqual(self.request(token, "ask", {"question":"demo-forbidden"})["status"], "blocked")
        def model(question, docs, settings):
            self.assertNotIn("@", str(docs)+question)
            return "demo-forbidden"
        self.engine.reg.models["extractive"] = model
        with patch.object(self.engine, "retrieve", return_value=[{"text":"a@demo.com", "id":"id"}]):
            result = self.request(token, "ask", {"question":"shipping b@demo.com"})
        self.assertEqual(result["reason"], "output_policy")

    def test_fail_closed(self):
        self.cfg["security"]["opa_url"] = "https://opa.invalid"
        with patch("aitrust.security.exchange") as client:
            for reply in ({}, {"result": "true"}, {"result": 1}, {"result":False}):
                client.return_value = reply
                with self.assertRaises(Forbidden):
                    self.request(self.token(), "ask", {"question":"shipping"})
            client.side_effect = Unavailable()
            with self.assertRaises(Unavailable):
                self.request(self.token(), "ask", {"question":"shipping"})
        self.assertEqual(self.engine.requests, 0)

    def test_http_services(self):
        calls = []
        secret = self.secret
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                calls.append((self.path, self.headers.get("X-Vault-Token"), data))
                if self.path == "/redirect":
                    self.send_response(307)
                    self.send_header("Location", "/vault")
                    self.end_headers()
                    return
                reply = {"/vault":{"data":{"data":{"checkpoint_key":secret}}}, "/opa":{"result":True},
                         "/analyze":[{"start":0, "end":3}]}[self.path]
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(reply).encode())
            do_POST = do_GET
        url = "http://127.0.0.1:" + str(self.serve(HTTPServer(("127.0.0.1", 0), Handler)))
        self.cfg["security"].update(vault_url=url+"/vault", opa_url=url+"/opa")
        os.environ["VAULT_TOKEN"] = "test"
        del os.environ["AITRUST_CHECKPOINT_KEY"]
        engine = Engine(self.cfg)
        self.assertEqual(engine.security.request(self.token(), "ask", {"question":"shipping"})["status"], "ok")
        self.cfg["security"]["presidio_url"] = url+"/analyze"
        self.assertEqual(engine.security.clean("Bob here"), "[REDACTED] here")
        with self.assertRaises(Unavailable):
            exchange(url+"/redirect", 2)
        self.assertEqual([c[0] for c in calls], ["/vault", "/opa", "/analyze", "/redirect"])
        self.assertEqual([c[1] for c in calls], ["test", None, None, None])
        self.assertNotIn("shipping", str(calls[1]))

    @unittest.skipUnless(os.getenv("AITRUST_SECURITY_SERVICES"), "requires Vault and OPA")
    def test_services_live(self):
        self.cfg["security"].update(vault_url="http://127.0.0.1:8200/v1/secret/data/aitrust",
                                    opa_url="http://127.0.0.1:8181/v1/data/aitrust/allow")
        del os.environ["AITRUST_CHECKPOINT_KEY"]
        request = Engine(self.cfg).security.request
        self.assertEqual(request(self.token(roles=["operator"]), "start", {"question":"shipping"})["status"],
                         "completed")
        with self.assertRaises(Forbidden):
            request(self.token(roles=["operator"]), "ask", {"tool":"lookup", "question":"shipping"})
