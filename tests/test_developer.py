import importlib.util
import json
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from urllib.request import urlopen
from unittest.mock import patch

from aitrust import Registry,load
from aitrust.client import APIError,Client
from aitrust.plugins import Catalog


class SDK(unittest.TestCase):
    def test_destinations(self):
        for url in ("http://remote.invalid","https://user@test.invalid","https://host/?key=x"):
            with self.assertRaises(ValueError):
                Client(url,"sandbox")
        with self.assertRaises(ValueError):
            Client("https://example.org","../other")

    def test_decision(self):
        c = Client("https://example.org","sandbox")
        with patch.object(c,"_json") as send:
            with self.assertRaises(ValueError):
                c.decide("r","a",approve="no")
            send.assert_not_called()
            c.decide("r","a",approve=False)
            send.assert_called_once_with("reject",run_id="r",approval_id="a")

    def test_truncated_stream(self):
        from unittest.mock import MagicMock
        response = MagicMock()
        response.__enter__.return_value = response
        response.headers.get_content_type.return_value = "text/event-stream"
        response.__iter__.return_value = iter([b'data: {"type":"delta","text":"partial"}'])
        with patch.object(Client,"_post",return_value=response):
            with self.assertRaises(EOFError):
                list(Client("https://example.org","sandbox").stream("test"))

    def test_plugins(self):
        manifest = json.loads(Path("config/developer.json").read_text())
        cfg = load()
        catalog = Catalog(Registry(),manifest)
        self.assertEqual(catalog.configure(cfg)["modules"]["experience"],"numbered")
        self.assertEqual(cfg["modules"]["experience"],"plain")
        self.assertEqual(catalog.configure(cfg,"compact")["retrieval"]["provider"],"jaccard")
        for invalid in ({"models":"chat"},{"retrieval":"import:plugin"}):
            manifest["plugins"][0]["adapters"] = invalid
            with self.assertRaises(ValueError):
                Catalog(Registry(),manifest)


@unittest.skipUnless(importlib.util.find_spec("fastapi") and importlib.util.find_spec("uvicorn"),"developer extra")
class Sandbox(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = "http://127.0.0.1:8092"
        cls.client = Client(cls.base,"sandbox",timeout=4)
        proc = subprocess.Popen([sys.executable,"-m","aitrust.developer"],stdout=subprocess.DEVNULL)
        cls.addClassCleanup(proc.wait,timeout=8)
        cls.addClassCleanup(proc.terminate)
        for _ in range(80):
            if proc.poll() is not None:
                raise RuntimeError("sandbox exited")
            try:
                with urlopen(cls.base+"/openapi.json",timeout=1) as response:
                    cls.schema = json.load(response)
                    return
            except OSError:
                time.sleep(.1)
        raise RuntimeError("sandbox failed to start")

    def test_contract(self):
        paths = self.schema["paths"]
        self.assertIn("/v1/{workspace}/ask",paths)
        content = paths["/v1/{workspace}/stream"]["post"]["responses"]["200"]["content"]
        self.assertIn("text/event-stream",content)
        self.assertNotIn("/admin/{workspace}",paths)

    def test_stream(self):
        result = self.client.ask("shipping")
        events = list(self.client.stream("shipping"))
        self.assertGreater(len(events),2)
        self.assertEqual("".join(e["text"] for e in events[:-1]),result["answer"])
        self.assertEqual(events[-1]["result"]["sources"],result["sources"])
        self.assertNotIn("answer",events[-1]["result"])

    def test_safe_failure(self):
        for q,status in [("demo-forbidden","blocked"),("zebra","abstain")]:
            event, = self.client.stream(q)
            self.assertEqual(event["type"],"done")
            self.assertEqual(event["result"]["status"],status)
            self.assertNotIn("answer",event["result"])

    def test_boundaries(self):
        for client,code in [(Client(self.base,"other"),404),(Client(self.base,"sandbox","test"),403)]:
            with self.assertRaises(APIError) as caught:
                client.ask("shipping")
            self.assertEqual(caught.exception.status,code)
        with self.assertRaises(APIError):
            self.client.ask("shipping",tool="lookup")

    def test_fastapi(self):
        from examples.integrations.support import Request,support
        self.assertEqual(support(Request(question="shipping"))["sources"],["delivery"])

    @unittest.skipUnless(Path("examples/integrations/dist/route.js").exists(),"build the TS examples")
    def test_typescript(self):
        subprocess.run(["node","examples/integrations/check.mjs"],check=True,timeout=20)

    @unittest.skipUnless(Path("developer/node_modules/swagger-ui-dist").exists(),"install developer assets")
    def test_portal(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("google-chrome"))
            page = browser.new_page()
            page.set_default_timeout(10000)
            page.goto(self.base)
            page.get_by_label("Client language").select_option(label="TypeScript")
            page.get_by_text("Continue").click()
            page.get_by_text("Run request").click()
            page.get_by_text("Get integration code").click()
            self.assertIn("client.stream",page.locator("#code").inner_text())
            page.set_viewport_size({"width":375,"height":812})
            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            page.goto(self.base+"/docs")
            page.locator(".opblock").first.wait_for()
            browser.close()
