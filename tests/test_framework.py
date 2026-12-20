import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from aitrust import Engine, Registry, load
from aitrust.api import server
from aitrust.assurance import assess


class Framework(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cfg = load()
        self.cfg["operations"]["audit"] = self.root / "audit.jsonl"
        self.engine = Engine(self.cfg)

    def test_retrieval(self):
        self.assertEqual(self.engine.run("shipping")["sources"], ["delivery"])

    def test_abstain(self):
        self.assertEqual(self.engine.run("zebra")["status"], "abstain")

    def test_tools(self):
        self.assertEqual(self.engine.run("returns","delete")["status"], "blocked")
        self.assertEqual(json.loads(self.engine.run("returns","lookup")["answer"]), ["returns"])

    def test_input_policy(self):
        self.assertEqual(self.engine.run("DEMO-FORBIDDEN")["status"], "blocked")
        self.assertEqual(self.engine.run("a"*1201)["status"], "blocked")

    def test_audit(self):
        self.engine.run("shipping secret")
        self.assertNotIn("secret", (self.root / "audit.jsonl").read_text())

    def test_request_limit(self):
        self.cfg["operations"]["max_requests"] = 1
        self.engine.run("returns")
        self.assertEqual(self.engine.run("returns")["reason"], "request_limit")

    def test_custom_model(self):
        reg = Registry()
        reg.models["sample"] = lambda q,d,c: "demo-forbidden"
        self.cfg["model"]["provider"] = "sample"
        self.cfg["operations"]["max_remote_calls"] = 1
        engine = Engine(self.cfg, reg)
        self.assertEqual(engine.run("returns")["reason"], "output_policy")
        self.assertEqual(engine.run("returns")["reason"], "model_budget")

    def test_failure(self):
        self.cfg["retrieval"]["source"] = self.root / "missing"
        self.assertEqual(self.engine.run("returns")["status"], "error")

    def test_bad_config(self):
        overlay = self.root / "overlay.toml"
        for value in ('[policy]\nunknown=true','[policy]\nmax_input_chars=-1',
                      '[model]\nprovider="chat"\nendpoint="http://example.com"'):
            overlay.write_text(value)
            with self.assertRaises(ValueError):
                load(overlay)

    def test_gate(self):
        evidence = json.loads(Path("templates/evidence.json").read_text())
        evidence["release"] = "r1"
        self.assertFalse(assess(evidence, "r1")["ready"])
        for r in evidence["assessments"].values():
            r.update(status="pass",reviewer="test",evidence="fixture")
        self.assertTrue(assess(evidence, "r1")["ready"])
        del evidence["assessments"]["CA-01"]
        self.assertFalse(assess(evidence,"r1")["ready"])
        with self.assertRaises(ValueError):
            assess(evidence,"r2")

    def test_gateway(self):
        self.cfg["model"].update(provider="chat",endpoint="http://localhost:8000/chat")
        self.cfg["operations"]["max_remote_calls"] = 1
        with patch.dict(os.environ, AI_MODEL_KEY="dummy"), patch("aitrust.plugins.build_opener") as op:
            response = op.return_value.open.return_value.__enter__.return_value
            response.read.return_value = b'{"choices":[{"message":{"content":"14 days"}}]}'
            self.assertEqual(Engine(self.cfg).run("returns")["answer"],"14 days")

    def test_api(self):
        self.cfg["server"]["port"] = 0
        token = "T"*32
        with patch.dict(os.environ, AI_API_TOKEN=token), server(self.engine) as http:
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                req = Request(f"http://127.0.0.1:{http.server_port}/v1/ask",b'{"question":"returns"}')
                with self.assertRaises(HTTPError) as error:
                    urlopen(req,timeout=3)
                self.assertEqual(error.exception.code,401)
                req.add_header("Authorization","Bearer "+token)
                with urlopen(req, timeout=3) as response:
                    self.assertEqual(json.load(response)["status"],"ok")
            finally:
                http.shutdown()
                thread.join()
