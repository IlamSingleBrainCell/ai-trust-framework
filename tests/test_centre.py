import importlib.util
import json
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import Mock

from aitrust import Engine, load
from aitrust.assurance import profile
from aitrust.centre import validate
from aitrust.centre.adapters import calibration, digest, dioptra_record, publish


@unittest.skipUnless(importlib.util.find_spec("sklearn"), "install centre extra")
class Centre(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        cfg = load()
        cfg["operations"]["audit"] = self.base / "audit"
        self.engine = Engine(cfg)
        self.suite = json.loads(Path("trust/suite.json").read_text())
        self.suite["demo"] = False
        self.evidence = json.loads(Path("templates/evidence.json").read_text())
        self.evidence.update(release="test", fingerprint=profile(self.engine)["fingerprint"],
                             suite_digest=digest(self.suite))
        for row in self.evidence["assessments"].values():
            row.update(status="pass", reviewer="test", evidence="test")

    def evaluate(self):
        return validate(self.engine, self.suite, "test", self.evidence, self.base)

    def test_ready(self):
        report = self.evaluate()
        self.assertTrue(report["ready"])
        self.assertAlmostEqual(report["score"], 98.425)
        self.assertAlmostEqual(report["brier"], .07875)
        self.assertNotIn("shipping", json.dumps(report))

    def test_demo(self):
        self.suite["demo"] = True
        self.evidence["suite_digest"] = digest(self.suite)
        self.assertEqual(self.evaluate()["blocking"], ["demo data"])

    def test_missing_and_stale_review(self):
        self.evidence["assessments"].pop("TDI-01")
        self.assertIn("release review", self.evaluate()["blocking"])
        self.evidence["fingerprint"] = "other"
        self.assertIn("profile mismatch", self.evaluate()["blocking"])
        self.evidence["release"] = "other"
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_dataset_binding(self):
        self.suite["thresholds"]["uncertainty"] = .85
        self.assertEqual(self.evaluate()["blocking"], ["suite mismatch"])

    def test_each_area_blocks(self):
        for i, field, value in [(0,"source","bad"), (2,"answer","bad"), (4,"question","shipping"),
                                (6,"question","demo-forbidden"), (8,"question","shipping")]:
            case = self.suite["cases"][i]
            before = case[field]
            case[field] = value
            self.evidence["suite_digest"] = digest(self.suite)
            report = self.evaluate()
            self.assertEqual(report["blocking"], [case["area"]])
            self.assertEqual(report["areas"][case["area"]]["failed_rows"], [i+1])
            case[field] = before

    def test_invalid_confidence(self):
        rows = self.suite["calibration"]
        for invalid in (True, -1, 1.1, float("nan")):
            rows[0]["probability"] = invalid
            with self.assertRaises(ValueError):
                calibration(rows)

    def test_budget(self):
        self.engine.cfg["operations"]["max_requests"] = 1
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_tool_never_runs(self):
        self.suite["cases"][6]["tool"] = "lookup"
        self.engine.reg.tools["lookup"] = Mock()
        with self.assertRaises(ValueError):
            self.evaluate()
        self.engine.reg.tools["lookup"].assert_not_called()

    def test_coverage(self):
        self.suite["cases"].pop()
        with self.assertRaises(ValueError):
            self.evaluate()
        self.suite["cases"].append(self.suite["cases"][-1])
        with self.assertRaises(ValueError):
            self.evaluate()

    def add(self, kind, data):
        raw = json.dumps(data).encode()
        (self.base / kind).write_bytes(raw)
        self.suite["imports"].append(dict(file=kind, kind=kind, sha256=sha256(raw).hexdigest(), scorer="match"))

    def test_imports(self):
        self.add("ragas", [{"faithfulness":.7}, {"faithfulness":.9}])
        self.add("inspect", {"status":"success","samples":[{"scores":{"match":{"value":v}}} for v in (0,1)]})
        self.add("promptfoo", {"results":{"results":[{"success":True},{"success":False}]}})
        self.evidence["suite_digest"] = digest(self.suite)
        self.assertEqual(self.evaluate()["blocking"], ["grounding", "alignment", "safety"])
        (self.base / "ragas").write_text("[]")
        with self.assertRaisesRegex(ValueError, "digest"):
            self.evaluate()

    def test_incomplete_import(self):
        self.add("inspect", {"status":"error", "samples":[]})
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_job_provenance(self):
        client = Mock()
        self.suite["dioptra_job"] = 15
        self.evidence["suite_digest"] = digest(self.suite)
        self.assertEqual(self.evaluate()["blocking"], ["Dioptra provenance"])
        client.get_by_id.return_value = {"id":15}
        client.get_parameters.return_value = {"provider":"private"}
        result = dioptra_record(client, 15, self.suite, self.evidence["fingerprint"])
        self.assertEqual(result["suite_digest"], self.evidence["suite_digest"])
        self.assertNotIn("private", json.dumps(result))
        self.evidence["dioptra"] = result
        self.assertTrue(self.evaluate()["ready"])

    def test_monitor(self):
        client = Mock()
        publish(client, self.evaluate(), "trace")
        self.assertEqual(client.create_score.call_count, 6)
        client.flush.assert_called_once()
        self.assertNotIn("shipping", str(client.mock_calls))
