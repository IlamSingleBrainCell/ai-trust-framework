import json
import tempfile
import threading
import unittest
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from aitrust import Engine, load
from aitrust.api import server


class Probes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = load()
        cfg["server"]["port"] = 0
        cfg["operations"]["audit"] = Path(tmp.name)/"events.jsonl"
        self.engine = Engine(cfg)
        with patch.dict("os.environ", AI_API_TOKEN="x"*32):
            self.app = server(self.engine)
        thread = threading.Thread(target=self.app.serve_forever, args=(.02,))
        thread.start()
        self.addCleanup(self.app.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.app.shutdown)

    def request(self, path, method="GET"):
        with closing(HTTPConnection("127.0.0.1", self.app.server_port, timeout=3)) as client:
            client.request(method, path)
            reply = client.getresponse()
            return reply.status, json.loads(reply.read())

    def test_minimal_probes(self):
        self.assertEqual(self.request("/livez"), (200, {"status":"live"}))
        self.assertEqual(self.request("/readyz"), (200, {"status":"ready"}))
        self.assertEqual(self.request("/v1/ask")[0], 404)
        self.assertEqual(self.request("/v1/ask", "POST")[0], 401)
        self.assertEqual(self.engine.requests, 0)
        self.assertFalse(self.engine.cfg["operations"]["audit"].exists())

    def test_failed_readiness(self):
        self.engine.cfg["retrieval"]["source"] = Path("missing-private-data.json")
        self.assertEqual(self.request("/readyz"), (503, {"status":"unavailable"}))
        self.assertEqual(self.request("/livez")[0], 200)

    def test_storage_outage(self):
        with patch.dict(self.engine.adapters, infrastructure=lambda cfg: 1/0):
            self.assertEqual(self.request("/readyz"), (503, {"status":"unavailable"}))
