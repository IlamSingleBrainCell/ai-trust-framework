"""Exercise real HTTP over loopback. No cloud credentials or external services."""
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from aitrust import Engine, load
from aitrust.assurance import profile, review
from aitrust.modules.gateway.managed import Router, Unavailable
from aitrust.providers import PROTOCOLS
from aitrust.modules.finops.report import events, summarize


def route(name="one", provider="openai"):
    row = {"id": name, "provider": provider, "name": "demo",
           "endpoint": "https://example.invalid/models"}
    if provider != "ollama":
        row["key_env"] = "TEST_PROVIDER_TOKEN"
    return row


def config(*routes):
    cfg = load()
    cfg["modules"]["gateway"] = cfg["model"]["provider"] = "managed"
    cfg["operations"]["max_remote_calls"] = 20
    cfg["routing"].update(routes=list(routes), backoff_ms=1)
    return cfg


class Routing(unittest.TestCase):
    def setUp(self):
        self.clock = 0
        self.cfg = config(route(), route("two"))["routing"]

    def router(self, **opts):
        return Router(dict(self.cfg, **opts), lambda: self.clock, lambda _: None)

    def test_priority_fallback(self):
        seen = []

        def send(name):
            seen.append(name)
            if name == "one":
                raise TimeoutError
            return "ok"

        self.assertEqual(self.router().dispatch(send, 5), "ok")
        self.assertEqual(seen, ["one", "two"])

    def test_round_robin(self):
        r = self.router(strategy="round_robin")
        self.assertEqual([r.dispatch(str, 1) for _ in range(3)], ["one", "two", "one"])

    def test_cost(self):
        for row, prices in zip(self.cfg["routes"], [(1, 5), (4, 1)]):
            row.update(input_usd_per_million=prices[0], output_usd_per_million=prices[1])
        r = self.router(strategy="cost")
        self.assertEqual(r.dispatch(str, 10), "two")
        self.assertEqual(r.dispatch(str, 10000), "one")

    def test_rate_window(self):
        r = self.router(requests_per_minute=1)
        self.assertEqual(r.dispatch(str, 1), "one")
        self.assertEqual(r.dispatch(str, 1), "two")
        with self.assertRaises(Unavailable):
            r.dispatch(str, 1)
        self.clock = 60
        self.assertEqual(r.dispatch(str, 1), "one")

    def test_breaker(self):
        r = self.router(failure_threshold=1, max_attempts=1, cooldown_seconds=10)
        with self.assertRaises(Unavailable):
            r.dispatch(lambda _: self.timeout(), 1)
        self.assertEqual(r.dispatch(str, 1), "two")
        self.clock = 10
        self.assertEqual(r.dispatch(str, 1), "one")
        self.assertEqual(r.health["one"].failures, 0)

    @staticmethod
    def timeout():
        raise TimeoutError

    def test_retry_after(self):
        r = self.router(max_attempts=1)

        def throttle(name):
            raise HTTPError("url", 429, "busy", {"Retry-After": "20"}, None)

        with self.assertRaises(Unavailable):
            r.dispatch(throttle, 1)
        self.assertEqual(r.dispatch(str, 1), "two")
        self.clock = 21
        self.assertEqual(r.dispatch(str, 1), "one")

    def test_invalid_configuration(self):
        for opts in ({"routes": []}, {"routes": [route(), route()]}, {"strategy":"random"},
                     {"max_attempts":9}, {"strategy":"cost"}, {"routes":[dict(route(), key="secret")]},
                     {"routes":[dict(route(), endpoint="http://remote.example/api")]},
                     {"routes":[dict(route(), endpoint="https://example.com?key=xyz")]},
                     {"routes":[dict(route(), provider="unsupported")]}):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                self.router(**opts)

    def test_templates(self):
        self.assertEqual(Engine(load("config/ollama.toml")).router.order(10), ["local"])
        with self.assertRaises(ValueError):
            Engine(load("config/providers.example.toml"))

    def test_review_bound_to_routes(self):
        cfg = config(route())
        engine = Engine(cfg)
        evidence = json.loads(Path("templates/evidence.json").read_text())
        evidence.update(release="v", fingerprint=profile(engine)["fingerprint"])
        self.assertTrue(review(engine, evidence, "v")["profile_matches"])
        cfg["routing"]["routes"][0]["name"] = "changed"
        self.assertFalse(review(Engine(cfg), evidence, "v")["profile_matches"])


OK = {"choices": [{"message": {"content": "three days"}}],
      "usage": {"prompt_tokens": 20, "completion_tokens": 3}}


class Transport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                cls.requests.append((self.path, self.headers, body))
                code, data = cls.responses.pop(0) if cls.responses else (500, {})
                self.send_response(code)
                if code == 307:
                    self.send_header("Location", "/leak")
                self.end_headers()
                self.wfile.write(json.dumps(data).encode())

        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "audit.jsonl"
        self.enterContext(patch.dict(os.environ, TEST_PROVIDER_TOKEN="fixture-only"))
        type(self).requests = []
        type(self).responses = []

    def app(self, *providers, budget=5):
        routes = []
        for i, provider in enumerate(providers):
            item = route(f"r{i}", provider)
            item.update(endpoint=f"http://127.0.0.1:{self.server.server_port}/models",
                        input_usd_per_million=1, output_usd_per_million=2)
            routes.append(item)
        cfg = config(*routes)
        cfg["operations"].update(audit=self.path, max_remote_calls=budget)
        return Engine(cfg)

    def test_all_providers(self):
        examples = {
            "ollama": {"message":{"content":"three days"}, "prompt_eval_count":20,"eval_count":3},
            "anthropic": {"content":[{"type":"text","text":"three days"}],
                          "usage":{"input_tokens":20,"output_tokens":3}},
            "gemini": {"candidates":[{"content":{"parts":[{"text":"three days"}]}}],
                       "usageMetadata":{"promptTokenCount":20,"candidatesTokenCount":3}}
        }
        for kind in PROTOCOLS:
            with self.subTest(provider=kind):
                self.responses.append((200, examples.get(kind, OK)))
                result = self.app(kind).run("shipping")
                self.assertEqual(result["answer"], "three days")
                self.assertEqual(result["attempts"][0]["estimated_usd"], "0.000026")
                path, headers, body = self.requests[-1]
                self.assertIn("delivery", json.dumps(body))
                if kind == "anthropic":
                    self.assertEqual(headers["x-api-key"], "fixture-only")
                    self.assertEqual(headers["anthropic-version"], "2023-06-01")
                elif kind == "gemini":
                    self.assertEqual(headers["x-goog-api-key"], "fixture-only")
                    self.assertEqual(path, "/models/demo:generateContent")
                elif kind == "ollama":
                    self.assertIsNone(headers["Authorization"])
                    self.assertFalse(body["stream"])
                elif kind == "azure_openai":
                    self.assertEqual(headers["api-key"], "fixture-only")
                else:
                    self.assertEqual(headers["Authorization"], "Bearer fixture-only")
        audit = self.path.read_text()
        for sensitive in ("fixture-only", "shipping", "three days"):
            self.assertNotIn(sensitive, audit)

    def test_fallback_and_budget(self):
        self.responses.extend([(503, {}), (200, OK)])
        app = self.app("openai", "custom", budget=2)
        self.assertEqual(app.run("shipping")["status"], "ok")
        self.assertEqual(app.route, ["r0", "r1"])
        self.assertEqual(app.run("shipping")["reason"], "model_budget")
        self.assertEqual(len(self.requests), 2)

    def test_retry_and_exhaustion(self):
        self.responses.extend([(503, {})] * 3)
        result = self.app("custom").run("shipping")
        self.assertEqual(result["reason"], "gateway_unavailable")
        self.assertEqual(len(self.requests), 3)

    def test_no_retry_on_auth_redirect_or_invalid_reply(self):
        for code in (401, 403, 307, 200):
            self.requests.clear()
            self.responses.append((code, {}))
            self.assertEqual(self.app("openai", "custom").run("shipping")["status"], "error")
            self.assertEqual(len(self.requests), 1)

    def test_refusal_and_policy(self):
        app = self.app("openai", "custom")
        self.assertEqual(app.run("demo-forbidden")["status"], "blocked")
        self.assertEqual(app.run("zebra")["status"], "abstain")
        self.assertEqual(self.requests, [])
        self.responses.append((200, {"choices":[{"message":{"refusal":"denied"}}]}))
        self.assertEqual(app.run("shipping")["status"], "abstain")
        self.assertEqual(len(self.requests), 1)

    def test_cost_unknown(self):
        self.responses.append((200, {"choices": OK["choices"]}))
        attempt = self.app("custom").run("shipping")["attempts"][0]
        self.assertIsNone(attempt["estimated_usd"])

    def test_missing_credentials(self):
        del os.environ["TEST_PROVIDER_TOKEN"]
        app = self.app("openai", "ollama")
        with self.assertRaises(ValueError):
            app.check()
        self.assertEqual(app.run("shipping")["status"], "error")
        self.assertEqual(self.requests, [])

    def test_audit_summary(self):
        for storage in ("jsonl", "sqlite"):
            with self.subTest(storage=storage):
                cfg = self.app("custom").cfg
                cfg["modules"]["storage"] = storage
                path = self.path.with_suffix("." + storage)
                cfg["operations"]["audit"] = path
                app = Engine(cfg)
                self.responses.extend([(503, {}), (200, OK)])
                self.assertEqual(app.run("shipping")["status"], "ok")
                row, = summarize(events(path, storage))
                self.assertEqual(row["errors"], 1)
                self.assertEqual(row["attempts"], 2)
                self.assertEqual(row["unpriced_attempts"], 1)
                self.assertEqual(row["estimated_subtotal_usd"], "0.000026")
                self.assertEqual(row["known_input_tokens"], 20)
