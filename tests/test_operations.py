import importlib.util
import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.request import urlopen

from aitrust import Engine, load
from aitrust.operations.budget import SpendLimit
from aitrust.operations.report import report


class Operations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = load("config/ollama.toml")
        self.cfg["operations"]["audit"] = Path(tmp.name)/"audit.jsonl"
        self.cfg["routing"]["routes"][0].update(input_usd_per_million=1, output_usd_per_million=2)
        self.cfg["routing"]["backoff_ms"] = 1
        self.telemetry = self.cfg["telemetry"]
        self.telemetry.update(enabled=True, daily_budget_usd="0.003", window=3)

    def engine(self, tokens=10):
        app = Engine(self.cfg)
        def generate(question, docs, settings):
            if tokens is not None:
                settings["record_usage"](tokens, 5)
            return "example reply"
        app.adapters["models"] = Mock(side_effect=generate)
        return app

    def test_reconcile_and_restart(self):
        app = self.engine()
        self.assertEqual(app.run("shipping")["status"], "ok")
        summary = report(self.engine())
        self.assertEqual(summary["budget"]["charged_or_reserved_usd"], "0.00002")
        self.assertEqual(summary["routes"][0]["known_output_tokens"], 5)
        self.assertIn("p95_ms", summary["routes"][0])
        self.assertEqual(summary["error_rate"], 0)

    def test_unknown_holds_budget(self):
        app = self.engine(None)
        self.assertEqual(app.run("shipping")["status"], "ok")
        restarted = self.engine()
        self.assertEqual(restarted.run("shipping")["reason"], "spend_limit")
        restarted.adapters["models"].assert_not_called()
        self.assertEqual(report(restarted)["alerts"], {"unknown_cost":1, "spend_limit":1})

    def test_timeout_retry_reserves_again(self):
        app = self.engine()
        app.adapters["models"].side_effect = TimeoutError
        self.assertEqual(app.run("shipping")["reason"], "spend_limit")
        self.assertEqual(app.adapters["models"].call_count, 1)

    def test_serializes_workers(self):
        apps = [self.engine() for _ in range(6)]
        def attempt(app):
            try:
                app.ops.budget.reserve(app.router.routes["local"], "shipping", [])
                return 1
            except SpendLimit:
                return 0
        with ThreadPoolExecutor(max_workers=6) as pool:
            self.assertEqual(sum(pool.map(attempt, apps)), 1)

    def test_tenant_and_day(self):
        self.engine(None).run("shipping")
        with patch("aitrust.operations.budget.today", return_value="2099-02-01"):
            self.assertEqual(self.engine().run("shipping")["status"], "ok")
        self.cfg["knowledge"]["tenant"] = "other"
        self.assertEqual(self.engine().run("shipping")["status"], "ok")

    def test_reject_unpriced_and_disabled(self):
        self.telemetry["enabled"] = False
        with self.assertRaises(ValueError):
            self.engine()
        self.telemetry["enabled"] = True
        route = self.cfg["routing"]["routes"][0]
        del route["input_usd_per_million"], route["output_usd_per_million"]
        with self.assertRaises(ValueError):
            self.engine()

    def test_spike(self):
        app = self.engine()
        for _ in range(3):
            app.run("shipping")
        app.adapters["models"] = self.engine(50).adapters["models"]
        app.run("shipping")
        self.assertEqual(report(app)["alerts"], {"cost_spike":1})

    def test_security_records_excluded(self):
        app = self.engine()
        app.security.record("abc", "user", "ask", "authorized")
        self.assertEqual(report(app)["requests"], 0)
        app.run("shipping")
        self.assertEqual(report(app)["requests"], 1)

    def test_content_guard(self):
        self.telemetry["capture_content"] = True
        with self.assertRaises(ValueError):
            self.engine()

    def receiver(self, status=204):
        calls = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                calls.append((self.path, self.headers, self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(status)
                if status == 307:
                    self.send_header("Location", "/other")
                self.end_headers()
        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval":.02})
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        return "http://127.0.0.1:"+str(server.server_port), calls

    def test_webhook_cooldown(self):
        url, calls = self.receiver()
        self.telemetry.update(webhook=True, daily_budget_usd="0.000001")
        with patch.dict(os.environ, AITRUST_ALERT_URL=url+"/events"):
            app = self.engine()
            for _ in range(2):
                self.assertEqual(app.run("shipping")["reason"], "spend_limit")
        self.assertEqual(len(calls), 1)
        self.assertEqual(json.loads(calls[0][2])["alerts"], ["spend_limit"])
        self.assertNotIn(b"shipping", calls[0][2])

    def test_webhook_redirect(self):
        url, calls = self.receiver(307)
        self.telemetry.update(webhook=True)
        with patch.dict(os.environ, AITRUST_ALERT_URL=url):
            self.assertEqual(self.engine(None).run("shipping")["status"], "ok")
        self.assertEqual(len(calls), 1)
        self.assertEqual(json.loads(self.cfg["operations"]["audit"].read_text())["webhook"], "failed")

    @unittest.skipUnless(importlib.util.find_spec("prometheus_client"), "install operations extra")
    def test_metrics(self):
        self.telemetry["metrics"] = True
        app = self.engine()
        app.run("shipping")
        server, thread = app.ops.metrics.serve(0)
        try:
            with urlopen(f"http://127.0.0.1:{server.server_port}/metrics", timeout=4) as r:
                body = r.read().decode()
            self.assertIn('aitrust_requests_total{status="ok"} 1.0', body)
            self.assertIn("aitrust_estimated_usd_total", body)
            self.assertIn("aitrust_tokens_total", body)
            self.assertNotIn("shipping", body)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_secure_content(self):
        try:
            from opentelemetry.sdk.trace import TracerProvider
            from cryptography.hazmat.primitives.asymmetric import rsa
            from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
            import jwt
        except ImportError:
            self.skipTest("install security and operations extras")
        url, calls = self.receiver(200)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
        self.telemetry.update(langfuse=True, capture_content=True)
        self.cfg["security"].update(enabled=True, audience="api", issuer="demo")
        with patch.dict(os.environ, LANGFUSE_BASE_URL=url, LANGFUSE_PUBLIC_KEY="test",
                        LANGFUSE_SECRET_KEY="fixture", AITRUST_PUBLIC_KEY=pem.decode()):
            app = self.engine()
            app.run("shipping user@example.org")
            app.run("demo-forbidden")
            app.ops.traces.provider.shutdown()
        payload = b"".join(row[2] for row in calls)
        self.assertIn(b"shipping [REDACTED]", payload)
        self.assertIn(b"example reply", payload)
        self.assertNotIn(b"user@example.org", payload)
        self.assertNotIn(b"demo-forbidden", payload)

    def test_trace_export(self):
        try:
            from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
        except ImportError:
            self.skipTest("install operations extra")
        url, calls = self.receiver(200)
        self.telemetry.update(otlp_url=url+"/v1/traces", langfuse=True)
        with patch.dict(os.environ, LANGFUSE_BASE_URL=url, LANGFUSE_PUBLIC_KEY="test", LANGFUSE_SECRET_KEY="fixture"):
            app = self.engine()
            tracer = app.ops.traces.provider
            with app.ops.parent("00-"+"a"*32+"-"+"b"*16+"-01"):
                app.run("shipping")
            tracer.force_flush()
            tracer.shutdown()
        self.assertEqual({row[0] for row in calls}, {"/v1/traces", "/api/public/otel/v1/traces"})
        for path, headers, payload in calls:
            self.assertEqual("Authorization" in headers, path.startswith("/api/"))
            self.assertNotIn(b"shipping", payload)
            self.assertNotIn(b"example reply", payload)
            spans = ExportTraceServiceRequest.FromString(payload).resource_spans[0].scope_spans[0].spans
            by_name = {s.name:s for s in spans}
            root = by_name["aitrust.request"]
            self.assertEqual(root.trace_id.hex(), "a"*32)
            self.assertEqual(by_name["aitrust.generation"].parent_span_id, root.span_id)
