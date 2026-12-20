import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aitrust import Engine, Registry, load
from aitrust.assurance import profile
from aitrust.knowledge.documents import documents, split
from aitrust.knowledge.embeddings import ollama


class Knowledge(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.cfg = load("config/knowledge.toml")
        self.k = self.cfg["knowledge"]
        self.k["directory"] = self.base / "indexes"
        self.cfg["operations"]["audit"] = self.base / "events.jsonl"
        self.path = self.base / "policies.json"
        self.cfg["retrieval"]["source"] = self.path
        self.path.write_text('[{"id":"shipping","text":"Delivery takes three days."},'
                             '{"id":"billing","text":"Receipts arrive by email."}]')
        self.app = Engine(self.cfg)

    def test_formats(self):
        for ext, data in {
            "html": "<style>hidden</style>Sample<script>hidden</script> text",
            "csv": "id,text\n1,Sample  text\n",
            "txt": "Sample\ttext",
            "jsonl": '{"id":"1","text":"Sample text"}',
            "json": '[{"id":"1","text":"Sample  text"}]'
        }.items():
            with self.subTest(ext=ext):
                path = self.base / ("input." + ext)
                path.write_text(data)
                self.assertEqual(documents(path)[0]["text"], "Sample text")

    @unittest.skipUnless(importlib.util.find_spec("docx"), "install documents extra")
    def test_word(self):
        from docx import Document
        path = self.base / "test.docx"
        doc = Document()
        doc.add_paragraph("first")
        doc.add_table(1, 1).cell(0, 0).text = "second"
        doc.save(path)
        self.assertEqual([r["text"] for r in documents(path)], ["first", "second"])

    @unittest.skipUnless(importlib.util.find_spec("pypdf") and importlib.util.find_spec("reportlab"),
                         "install pypdf and reportlab")
    def test_pdf(self):
        from reportlab.pdfgen.canvas import Canvas
        path = self.base / "test.pdf"
        pdf = Canvas(str(path))
        pdf.drawString(50, 600, "Shipping terms")
        pdf.save()
        self.assertEqual(documents(path), [{"id":"page-1","text":"Shipping terms"}])

    def test_chunking(self):
        self.k.update(chunk_words=3, overlap=1, chunker="words")
        self.assertEqual(list(split("a b c d e", self.k)), ["a b c","c d e"])
        self.k.update(chunker="sentences", overlap=0)
        self.assertEqual(list(split("a b. c d", self.k)), ["a b.","c d"])
        self.k["overlap"] = 3
        with self.assertRaises(ValueError):
            Engine(self.cfg)

    def test_citations_and_metadata(self):
        summary = self.app.index.build()
        result = self.app.run("delivery")
        ref, = result["references"]
        self.assertEqual(ref["record"], "shipping")
        self.assertEqual(ref["version"], summary["version"])
        self.assertEqual(ref["chunk"], 1)
        event = json.loads(self.cfg["operations"]["audit"].read_text())
        self.assertEqual(event["knowledge_version"], summary["version"])
        self.assertNotIn("Delivery", str(event))
        self.assertEqual(self.app.run("zebra")["status"], "abstain")

    def test_version_and_expiry(self):
        with self.assertRaises(ValueError):
            self.app.check()
        self.app.index.build()
        old = profile(self.app)["fingerprint"]
        self.path.write_text('[{"id":"s","text":"Changed policy"}]')
        self.assertEqual(self.app.run("delivery")["status"], "error")
        self.app.index.build()
        self.assertNotEqual(profile(self.app)["fingerprint"], old)
        with patch("aitrust.knowledge.time.time", return_value=10**11):
            with self.assertRaises(ValueError):
                self.app.check()

    def test_no_cross_tenant(self):
        self.app.index.build()
        self.app.run("delivery", session="s")
        from copy import deepcopy
        other = deepcopy(self.cfg)
        other["knowledge"]["tenant"] = "other"
        peer = Engine(other)
        self.assertEqual(peer.run("delivery")["status"], "error")
        self.assertEqual(peer.memory.history("s"), [])
        peer.index.build()
        self.assertNotEqual(peer.index.read()["namespace"], self.app.index.read()["namespace"])
        peer.index.manifest.write_bytes(self.app.index.manifest.read_bytes())
        with self.assertRaises(ValueError):
            peer.check()
        other["knowledge"]["tenant"] = "../escape"
        with self.assertRaises(ValueError):
            Engine(other)

    def test_no_partial_publish(self):
        self.app.index.build()
        before = self.app.index.manifest.read_bytes()
        self.app.index.encoder = lambda texts, cfg: [[1.0] for t in texts]
        with self.assertRaises(ValueError):
            self.app.index.build()
        self.assertEqual(before, self.app.index.manifest.read_bytes())

    def test_memory(self):
        for backend in ("recent","sqlite"):
            self.k.update(memory=backend, turns=1)
            app = Engine(self.cfg)
            app.index.build()
            app.run("delivery", session="a")
            self.assertEqual(app.run("what about it", session="b")["status"], "abstain")
            if backend == "sqlite":
                app = Engine(self.cfg)
            self.assertEqual(app.run("what about it", session="a")["status"], "ok")
            self.assertEqual(len(app.memory.history("a")), 1)
            app.memory.forget("a")
            self.assertEqual(app.memory.history("a"), [])
            app.run("demo-forbidden", session="a")
            self.assertEqual(app.memory.history("a"), [])
            app.run("delivery", session="a")
            with patch("aitrust.knowledge.memory.time.time", return_value=10**11):
                self.assertEqual(app.memory.history("a"), [])

    def test_semantic_plugin(self):
        self.k.update(mode="semantic", dimensions=2, embedding="fixture")
        reg = Registry()
        reg.embeddings["fixture"] = lambda texts, cfg: [
            [1,0] if any(t in s.lower() for t in ("delivery","shipment")) else [0,1] for s in texts
        ]
        app = Engine(self.cfg, reg)
        app.index.build()
        self.assertEqual(app.retrieve("shipment")[0]["record"], "shipping")

    def test_rerank(self):
        self.k.update(mode="keyword", rerank=True)
        self.path.write_text('[{"id":"1","text":"days three takes"},'
                             '{"id":"2","text":"takes three days"}]')
        self.app.index.build()
        self.assertEqual(self.app.retrieve("three days")[0]["record"], "2")

    def test_ollama(self):
        with patch("aitrust.knowledge.embeddings.build_opener") as op:
            response = op.return_value.open.return_value.__enter__.return_value
            response.read.return_value = b'{"embeddings":[[1,2]]}'
            self.assertEqual(ollama(["example"], self.k), [[1,2]])
            request = op.return_value.open.call_args.args[0]
            self.assertEqual(json.loads(request.data)["input"], ["example"])

    def test_embedding_url(self):
        self.k["embedding_url"] = "http://remote.example/embed"
        with self.assertRaises(ValueError):
            Engine(self.cfg)

    def test_bad_document(self):
        self.path.write_text('[]')
        with self.assertRaises(ValueError):
            self.app.index.build()


@unittest.skipUnless(os.getenv("AITRUST_SERVICE_TESTS") == "1", "requires ephemeral test services")
class Services(unittest.TestCase):
    def test_backends(self):
        import psycopg
        with psycopg.connect(os.environ["AITRUST_POSTGRES_DSN"]) as db:
            db.execute("CREATE EXTENSION IF NOT EXISTS vector")
        with tempfile.TemporaryDirectory() as tmp:
            for backend in ("pgvector","qdrant","chroma"):
                with self.subTest(backend=backend):
                    cfg = load("config/knowledge.toml")
                    cfg["knowledge"].update(backend=backend, directory=Path(tmp), memory="redis",
                                            tenant=backend, mode="semantic")
                    cfg["operations"]["audit"] = Path(tmp) / "audit.jsonl"
                    app = Engine(cfg)
                    app.index.build()
                    response = app.run("shipping", session="test")
                    self.assertEqual(response["status"], "ok", response)
                    self.assertEqual(response["references"][0]["record"], "delivery")
                    self.assertEqual(app.memory.history("test")[0][0], "shipping")
                    app.memory.forget("test")
                    self.assertEqual(app.memory.history("test"), [])
