import json
import time
import uuid
from threading import RLock
from .plugins import Registry


class Engine:
    """One application instance owns a request budget and a metadata-only audit sink."""
    def __init__(self, cfg, registry=None):
        self.cfg = cfg
        self.reg = registry or Registry()
        self.model = cfg["model"]["provider"]
        self.retrieval = cfg["retrieval"]["provider"]
        if self.model not in self.reg.models or self.retrieval not in self.reg.retrievers:
            raise ValueError("unknown provider")
        if set(cfg["policy"]["tools"]) - self.reg.tools.keys():
            raise ValueError("unregistered tool")
        self.requests = self.remote_calls = 0
        self.lock = RLock()

    def run(self, question, tool=None):
        with self.lock:
            start = time.monotonic()
            self.requests += 1
            try:
                result = self._execute(question, tool)
            except Exception:
                result = {"status": "error", "reason": "adapter_failure"}
            result["trace"] = uuid.uuid4().hex
            event = {"trace": result["trace"], "time": time.time(), "status": result["status"],
                     "model": self.model, "duration_ms": round(1000 * (time.monotonic() - start)),
                     "remote_calls": self.remote_calls}
            audit = self.cfg["operations"]["audit"]
            audit.parent.mkdir(parents=True, exist_ok=True)
            with audit.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(event) + "\n")
            return result

    def _execute(self, question, tool):
        p, ops = self.cfg["policy"], self.cfg["operations"]
        if self.requests > ops["max_requests"]:
            return {"status": "blocked", "reason": "request_limit"}
        def forbidden(text):
            return any(t.casefold() in text.casefold() for t in p["blocked_terms"])
        if (not isinstance(question, str) or not question.strip()
                or len(question) > p["max_input_chars"] or forbidden(question)):
            return {"status": "blocked", "reason": "input_policy"}
        if tool is not None and tool not in p["tools"]:
            return {"status": "blocked", "reason": "tool_policy"}
        docs = self.reg.retrievers[self.retrieval](question, self.cfg["retrieval"])
        if not docs and p["require_sources"]:
            return {"status": "abstain", "reason": "no_sources"}
        if tool is not None:
            value = self.reg.tools[tool](question, docs)
            answer = json.dumps(value, ensure_ascii=False)
        else:
            if self.model != "extractive":
                if self.remote_calls >= ops["max_remote_calls"]:
                    return {"status": "blocked", "reason": "model_budget"}
                self.remote_calls += 1
            answer = self.reg.models[self.model](question, docs, self.cfg["model"])
        if not isinstance(answer, str) or not answer.strip() or answer.strip() == "UNKNOWN":
            return {"status": "abstain", "reason": "insufficient_evidence"}
        if len(answer) > p["max_output_chars"] or forbidden(answer):
            return {"status": "blocked", "reason": "output_policy"}
        return {"status": "ok", "answer": answer, "sources": [d["id"] for d in docs]}
