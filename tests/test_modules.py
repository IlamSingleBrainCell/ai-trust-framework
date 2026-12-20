import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock
from urllib.error import URLError

from aitrust import Engine, Registry, load
from aitrust.assurance import profile, review
from aitrust.modules import MODULES


class ModuleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cfg = load()
        self.cfg["operations"]["audit"] = self.root / "events.jsonl"
        self.reg = Registry()
        self.app = Engine(self.cfg, self.reg)

    def test_models(self):
        self.assertEqual(self.reg.models["first"]("q", [], {}), "UNKNOWN")

    def test_engineering(self):
        cases = [{"question": "shipping", "status": "abstain"}]
        report = self.app.adapters["engineering"](self.app.run, cases, "demo")
        self.assertEqual(report["failed_rows"], [1])

    def test_serving(self):
        with self.assertRaises(ValueError):
            self.app.adapters["serving"](lambda *args: None, "q", [], {})

    def test_gateway(self):
        self.cfg["modules"]["gateway"] = "local_fallback"
        self.cfg["model"]["provider"] = "unavailable"
        self.reg.register("models", "unavailable", Mock(side_effect=URLError("offline")))
        self.cfg["operations"]["max_remote_calls"] = 1
        app = Engine(self.cfg, self.reg)
        self.assertEqual(app.run("shipping")["status"], "ok")
        self.assertEqual(app.route, ["unavailable", "extractive"])
        self.assertEqual(app.run("shipping")["reason"], "model_budget")

    def test_data(self):
        source = self.root / "demo.jsonl"
        record = '{"id":"tag","text":"Hello World","private":"secret"}\n'
        source.write_text(record)
        self.cfg["modules"]["data"] = "jsonl"
        self.cfg["retrieval"]["source"] = source
        app = Engine(self.cfg)
        self.assertEqual(app.retrieve("hello"), [{"id":"tag", "text":"Hello World"}])
        source.write_text(record * 2)
        with self.assertRaises(ValueError):
            app.check()

    def test_retrieval(self):
        records = [{"id":"a","text":"blue green"}, {"id":"b","text":"blue"}]
        cfg = dict(self.cfg["retrieval"], reader=lambda path: records)
        self.assertEqual(self.reg.retrievers["jaccard"]("blue", cfg)[0]["id"], "b")

    def test_storage(self):
        cfg = load("config/strict.toml")
        path = self.root / "events.sqlite"
        cfg["operations"]["audit"] = path
        result = Engine(cfg).run("shipping")
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT trace FROM events").fetchone()[0], result["trace"])

    def test_orchestration(self):
        respond = Mock()
        result = self.reg.adapters["orchestration"]["grounded"]("q", lambda q: [], respond)
        self.assertEqual(result["status"], "abstain")
        respond.assert_not_called()

    def test_tools(self):
        self.assertEqual(self.app.run("shipping", "lookup")["answer"], '["delivery"]')

    def test_experience(self):
        self.cfg["modules"]["experience"] = "numbered"
        result = Engine(self.cfg).run("shipping")
        self.assertEqual(result["citations"], [{"number": 1, "id": "delivery"}])

    def test_security(self):
        self.cfg["modules"]["security"] = "no_email"
        app = Engine(self.cfg)
        self.assertEqual(app.run("shipping a@example.com")["reason"], "input_policy")

    def test_validation(self):
        self.cfg["modules"]["validation"] = "verbatim"
        self.reg.register("models", "bad", lambda *args: "unsupported claim")
        self.cfg["model"]["provider"] = "bad"
        self.cfg["operations"]["max_remote_calls"] = 1
        self.assertEqual(Engine(self.cfg, self.reg).run("shipping")["status"], "abstain")

    def test_observability(self):
        self.app.run("shipping")
        event = json.loads(self.cfg["operations"]["audit"].read_text())
        self.assertEqual(event["route"], ["extractive"])
        self.assertNotIn("shipping", str(event))

    def test_finops(self):
        self.assertFalse(self.app.adapters["finops"]("remote_calls", 0, self.cfg["operations"]))

    def test_infrastructure(self):
        self.assertEqual(self.app.check()["audit_directory"], "writable")

    def test_swap_every_module(self):
        self.assertEqual(len(MODULES), 15)
        for area in MODULES:
            with self.subTest(area=area):
                cfg = load()
                reg = Registry()
                fn = Mock(wraps=self.app.adapters[area])
                reg.register(area, "replacement", fn)
                if area == "models":
                    cfg["model"]["provider"] = "replacement"
                    cfg["operations"]["max_remote_calls"] = 1
                elif area == "retrieval":
                    cfg["retrieval"]["provider"] = "replacement"
                else:
                    cfg["modules"][area] = "replacement"
                cfg["operations"]["audit"] = self.root / "events.jsonl"
                app = Engine(cfg, reg)
                app.check()
                app.adapters["engineering"](app.run, [{"question":"zebra","status":"abstain"}], "test")
                self.assertEqual(app.run("shipping")["status"], "ok")
                app.run("shipping", "lookup")
                self.assertTrue(fn.called)

    def test_reject_unknown(self):
        self.cfg["modules"]["data"] = "unregistered"
        with self.assertRaises(ValueError):
            Engine(self.cfg)

    def test_review(self):
        evidence = json.loads(Path("templates/evidence.json").read_text())
        evidence["release"] = "test"
        for row in evidence["assessments"].values():
            row.update(status="pass", evidence="test", reviewer="fixture")
        self.assertFalse(review(self.app, evidence, "test")["ready"])
        evidence["fingerprint"] = profile(self.app)["fingerprint"]
        self.assertTrue(review(self.app, evidence, "test")["ready"])
        evidence["assessments"]["CA-01"]["status"] = "pending"
        self.assertIn("orchestration", review(self.app, evidence, "test")["blocked_modules"])
        self.cfg["policy"]["max_input_chars"] += 1
        self.assertFalse(review(Engine(self.cfg), evidence, "test")["profile_matches"])
