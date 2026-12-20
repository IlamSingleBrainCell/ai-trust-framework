"""Versioned, per-tenant retrieval with a local manifest and interchangeable indexes."""
import hashlib
import json
import math
import os
import re
import time
import uuid
from urllib.parse import urlsplit

from .documents import chunks
from .embeddings import embed
from ..modules.retrieval import tokens


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", value):
        raise ValueError("invalid tenant or session ID")
    return value


def validate_config(cfg):
    identifier(cfg["tenant"])
    if cfg["chunker"] not in ("words", "sentences") or not 0 <= cfg["overlap"] < cfg["chunk_words"]:
        raise ValueError("invalid chunk settings")
    if (not 0 < cfg["min_score"] <= 1 or cfg["mode"] not in ("semantic","hybrid","keyword")
            or not 1 <= cfg["dimensions"] <= 4096 or not 1 <= cfg["turns"] <= 100):
        raise ValueError("invalid knowledge settings")
    url = urlsplit(cfg["embedding_url"])
    if (not url.hostname or url.username is not None or url.query or url.fragment or
            (url.scheme != "https" and not (url.scheme == "http" and
             url.hostname in ("localhost", "127.0.0.1", "::1")))):
        raise ValueError("use loopback HTTP or HTTPS for embeddings")


def indexed(question, settings):
    return settings["index"].search(question)


class Index:
    def __init__(self, engine):
        self.cfg = cfg = engine.cfg["knowledge"]
        validate_config(cfg)
        self.source = engine.cfg["retrieval"]["source"]
        self.reader = engine.adapters["data"]
        self.top = engine.cfg["retrieval"]["top_k"]
        self.directory = cfg["directory"] / cfg["tenant"]
        if self.directory.is_symlink():
            raise ValueError("tenant folder cannot be a symlink")
        self.manifest = self.directory / "active.json"
        if cfg["backend"] not in engine.reg.vector_stores or cfg["embedding"] not in engine.reg.embeddings:
            raise ValueError("unknown knowledge adapter")
        self.factory = engine.reg.vector_stores[cfg["backend"]]
        self.encoder = engine.reg.embeddings[cfg["embedding"]]
        self.reader_id = engine.selected["data"]

    def version(self):
        if self.source.stat().st_size > 16 * 1024 * 1024:
            raise ValueError("source exceeds 16 MiB")
        return hashlib.sha256(self.source.read_bytes()).hexdigest()

    def signature(self, version):
        fields = ("tenant", "chunker", "chunk_words", "overlap", "embedding", "embedding_model",
                  "embedding_url", "dimensions", "backend", "mode")
        values = [version, self.reader_id] + [self.cfg[k] for k in fields]
        return hashlib.sha256(json.dumps(values).encode()).hexdigest()

    def store(self, snapshot):
        return self.factory(self.directory, snapshot["namespace"], self.cfg["dimensions"])

    def build(self):
        version = self.version()
        rows = chunks(self.reader(self.source), self.cfg)
        snapshot = {"tenant": self.cfg["tenant"], "version": version,
                    "signature": self.signature(version), "indexed_at": time.time(),
                    "namespace": "at_" + uuid.uuid4().hex, "chunks": rows}
        self.directory.mkdir(parents=True, exist_ok=True)
        if self.cfg["mode"] != "keyword":
            if len(rows) * self.cfg["dimensions"] > 4_000_000:
                raise ValueError("index exceeds the local vector limit")
            vectors = embed([r["text"] for r in rows], self.encoder, self.cfg)
            self.store(snapshot).put(vectors)
        if self.version() != version:
            raise ValueError("source changed during indexing")
        temp = self.directory / (snapshot["namespace"] + ".tmp")
        temp.write_text(json.dumps(snapshot), encoding="utf-8")
        os.replace(temp, self.manifest)
        return self.summary(snapshot)

    def read(self):
        if not self.manifest.is_file():
            raise ValueError("missing index, run ingest")
        snapshot = json.loads(self.manifest.read_text(encoding="utf-8"))
        if (snapshot["tenant"] != self.cfg["tenant"] or snapshot["version"] != self.version()
                or snapshot["signature"] != self.signature(snapshot["version"])
                or not re.fullmatch(r"at_[0-9a-f]{32}", snapshot["namespace"])):
            raise ValueError("source or index configuration changed, run ingest")
        if not 0 <= time.time() - snapshot["indexed_at"] <= self.cfg["max_age_hours"] * 3600:
            raise ValueError("index expired, review source and run ingest")
        return snapshot

    def summary(self, snapshot):
        return {"tenant": snapshot["tenant"], "version": snapshot["version"],
                "indexed_at": snapshot["indexed_at"], "chunks": len(snapshot["chunks"]),
                "backend": self.cfg["backend"], "embedding": self.cfg["embedding"],
                "manifest_sha256": hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()}

    def search(self, question):
        snapshot = self.read()
        rows = snapshot["chunks"]
        cfg = self.cfg
        terms = tokens(question)
        if not terms:
            return []
        dense = {}
        if cfg["mode"] != "keyword":
            vector, = embed([question], self.encoder, cfg)
            hits = self.store(snapshot).search(vector, min(len(rows), self.top * 5))
            for i, score in hits:
                if type(i) is not int or not 0 <= i < len(rows) or not math.isfinite(score):
                    raise ValueError("invalid vector hit")
                dense[i] = max(0, min(1, score))
        ranked = []
        for i, row in enumerate(rows):
            words = tokens(row["text"])
            overlap = len(terms & words)
            lexical = overlap / len(terms)
            semantic = dense.get(i, 0)
            score = {"keyword": lexical, "semantic": semantic,
                     "hybrid": 0.5 * (lexical + semantic)}[cfg["mode"]]
            if score >= cfg["min_score"]:
                if cfg["rerank"]:
                    score += 0.15 * overlap / len(terms | words)
                    score += 0.1 * (question.casefold() in row["text"].casefold())
                ranked.append((score, row))
        ranked.sort(key=lambda pair: -pair[0])
        return [dict(row, version=snapshot["version"], source=self.source.name)
                for _, row in ranked[:self.top]]
