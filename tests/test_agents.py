import importlib.util
import json
import os
import socket
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from aitrust import Engine, Workflow, load
from aitrust.connectors import invoke, operation, validate


class Workflows(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cfg = load("config/agents.toml")
        self.cfg["operations"]["audit"] = self.root / "events.jsonl"
        self.settings = self.cfg["workflow"]
        self.settings["journal"] = self.root / "journal.sqlite"
        self.plan = self.settings["definition"]

    def flow(self):
        return Workflow(Engine(self.cfg))

    def pending(self):
        self.plan["connectors"] = {"notify":{"kind":"webhook", "endpoint":"https://example.invalid/hook"}}
        self.settings["allowed"].append("notify")
        self.plan["steps"].append({"id":"receipt", "agent":"notify", "inputs":["reply"]})
        with patch("aitrust.agents.invoke") as send:
            result = self.flow().start("shipping", "sender")
            send.assert_not_called()
        self.assertEqual(result["status"], "pending")
        self.assertIn("three business days", result["approval"]["payload"])
        return result["id"], result["approval"]["id"]

    def test_local(self):
        result = self.flow().start("shipping", "user")
        self.assertEqual(result["status"], "completed")
        self.assertIn("delivery", result["answer"])
        self.assertEqual(self.flow().status(result["id"]), result)
        self.assertEqual(self.flow().start("zebra", "user")["status"], "abstain")
        self.assertEqual(self.flow().start("demo-forbidden", "user")["status"], "blocked")

    def test_custom_fan_in(self):
        app = Engine(self.cfg)
        app.reg.agents["join"] = lambda engine, text: text
        self.settings["allowed"].append("join")
        self.plan["steps"][-1].update(agent="join", inputs=["question", "verified"])
        self.assertTrue(Workflow(app).start("shipping", "user")["answer"].startswith("shipping\n"))

    def test_bad_plans(self):
        for changes in ({"inputs":["future"]}, {"id":"question"}, {"agent":"unknown"},
                        {"inputs":[]}, {"inputs":["question","question"]}, {"other":1}):
            with self.subTest(changes=changes):
                with patch.dict(self.plan["steps"][0], changes):
                    with self.assertRaises(ValueError):
                        self.flow()
        self.settings["max_steps"] = 1
        with self.assertRaises(ValueError):
            self.flow()

    def test_external_once(self):
        run, key = self.pending()
        with patch("aitrust.agents.invoke", return_value="done") as send:
            with self.assertRaises(ValueError):
                self.flow().decision(run, key, "sender", True)
            with self.assertRaises(ValueError):
                self.flow().decision(run, "other", "reviewer", True)
            result = self.flow().decision(run, key, "reviewer", True)
            self.assertEqual(result["answer"], "done")
            with self.assertRaises(ValueError):
                self.flow().decision(run, key, "reviewer", True)
            send.assert_called_once()
        with closing(sqlite3.connect(self.settings["journal"])) as db:
            rows = db.execute("SELECT status, actor FROM events").fetchall()
            self.assertIn(("dispatching","reviewer"), rows)

    def test_concurrent_claim(self):
        run, key = self.pending()
        flow = self.flow()
        stale = flow.journal.read(run)
        flow.decision(run, key, "reviewer", False)
        with self.assertRaises(ValueError):
            flow.journal.save(stale, "dispatching", "receipt", "reviewer")

    def test_no_cross_tenant(self):
        run, _ = self.pending()
        self.cfg["knowledge"]["tenant"] = "another"
        with self.assertRaises(ValueError):
            self.flow().status(run)

    def test_reject(self):
        run, key = self.pending()
        with patch("aitrust.agents.invoke") as send:
            self.assertEqual(self.flow().decision(run,key,"reviewer",False)["status"], "rejected")
            send.assert_not_called()

    def test_expired(self):
        run, key = self.pending()
        with patch("aitrust.agents.time.time", return_value=10**11), patch("aitrust.agents.invoke") as send:
            self.assertEqual(self.flow().decision(run,key,"reviewer",True)["status"], "expired")
            send.assert_not_called()

    def test_changed_policy(self):
        run, key = self.pending()
        self.cfg["policy"]["max_output_chars"] -= 1
        with patch("aitrust.agents.invoke") as send:
            self.assertEqual(self.flow().decision(run,key,"reviewer",True)["status"], "expired")
            send.assert_not_called()

    def test_ambiguous_failure(self):
        run, key = self.pending()
        with patch("aitrust.agents.invoke", side_effect=TimeoutError):
            self.assertEqual(self.flow().decision(run,key,"reviewer",True)["status"], "uncertain")
            with self.assertRaises(ValueError):
                self.flow().decision(run,key,"reviewer",True)

    def test_output_policy(self):
        run, key = self.pending()
        with patch("aitrust.agents.invoke", return_value="demo-forbidden"):
            self.assertEqual(self.flow().decision(run,key,"reviewer",True)["status"], "blocked")

    def test_load_example(self):
        path = self.root / "local.toml"
        path.write_text('[workflow]\nplan="workflows/enterprise.example.toml"\n'
                        'allowed=["catalog","lookup","specialist","notify"]\n')
        cfg = load(path)
        cfg["workflow"]["journal"] = self.settings["journal"]
        workflow = Workflow(Engine(cfg))
        self.assertEqual(workflow.start("shipping","operator")["approval"]["operation"]["path"], "/lookup")
        cfg["workflow"]["max_external_calls"] = 1
        with self.assertRaises(ValueError):
            Workflow(Engine(cfg))

    @unittest.skipUnless(importlib.util.find_spec("langgraph"), "install agents extra")
    def test_langgraph(self):
        self.settings["runtime"] = "langgraph"
        self.assertEqual(self.flow().start("shipping","user")["status"], "completed")
        run, key = self.pending()
        with patch("aitrust.agents.invoke", return_value="ok"):
            self.assertEqual(self.flow().decision(run,key,"reviewer",True)["status"], "completed")


class Connectors(unittest.TestCase):
    def test_bad_endpoints(self):
        for endpoint in ["http://example.com", "https://a@host", "https://example.com?token=test"]:
            with self.assertRaises(ValueError):
                validate({"endpoint":endpoint,"kind":"webhook"})

    def test_openapi_contract(self):
        spec = json.loads(Path("workflows/catalog.json").read_text())
        self.assertEqual(operation(spec,"lookup")["method"],"GET")
        with self.assertRaises(ValueError):
            operation(spec,"other")
        schema = {"type":"object","properties":{"query":{"type":"string"}}}
        spec["paths"] = {"/add":{"post":{"operationId":"add","requestBody":{
            "content":{"application/json":{"schema":schema}}}}}}
        self.assertEqual(operation(spec,"add")["method"],"POST")
        schema["properties"]["query"]["type"] = "number"
        with self.assertRaises(ValueError):
            operation(spec,"add")

    def test_http_contracts(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.path, body, self.headers))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"message":{"role":"ROLE_AGENT","parts":[{"text":"ok"}]}}')

            def do_GET(self):
                seen.append((self.path, {}, self.headers))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"price":10}')

        with HTTPServer(("127.0.0.1",0), Handler) as http:
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{http.server_port}"
                with patch.dict(os.environ, TEST_KEY="fixture"):
                    invoke({"kind":"webhook","endpoint":url,"key_env":"TEST_KEY"}, "hi", "id", 3)
                self.assertEqual(seen[-1][2]["Authorization"], "Bearer fixture")
                self.assertEqual(seen[-1][1]["event_id"], "id")
                self.assertEqual(invoke({"kind":"a2a","endpoint":url+"/message:send"}, "hi","a",3), "ok")
                self.assertEqual(seen[-1][1]["message"]["role"], "ROLE_USER")
                self.assertEqual(seen[-1][2]["A2A-Version"], "1.0")
                binding = operation(json.loads(Path("workflows/catalog.json").read_text()), "lookup")
                invoke({"kind":"openapi","endpoint":url,"binding":binding},"a & b","key",3)
                self.assertEqual(seen[-1][0],"/lookup?query=a+%26+b")
            finally:
                http.shutdown()
                thread.join()

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "install agents extra")
    def test_mcp_loopback(self):
        import uvicorn
        from mcp.server.fastmcp import FastMCP
        app = FastMCP("fixture", stateless_http=True, json_response=True)

        @app.tool()
        def lookup(query: str) -> str:
            return "found " + query

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            server = uvicorn.Server(uvicorn.Config(app.streamable_http_app(), log_level="error"))
            thread = threading.Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
            thread.start()
            try:
                deadline = time.monotonic() + 5
                while not server.started and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertTrue(server.started)
                target = {"kind":"mcp", "tool":"lookup", "field":"query",
                          "endpoint":f"http://127.0.0.1:{port}/mcp"}
                self.assertEqual(invoke(target,"shipping","id",5), "found shipping")
            finally:
                server.should_exit = True
                thread.join(5)
