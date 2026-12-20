import time
import uuid
from threading import RLock
from .plugins import Registry
from .modules.data import validate


class Engine:
    """One application instance owns a request budget and a metadata-only audit sink."""
    def __init__(self, cfg, registry=None):
        self.cfg = cfg
        self.reg = registry or Registry()
        self.selected, self.adapters = self.reg.bind(cfg)
        self.model = self.selected["models"]
        self.retrieval = self.selected["retrieval"]
        if set(cfg["policy"]["tools"]) - self.reg.tools.keys():
            raise ValueError("unregistered tool")
        self.requests = self.remote_calls = 0
        self.lock = RLock()

    def retrieve(self, question):
        settings = dict(self.cfg["retrieval"], reader=self.adapters["data"])
        return validate(self.adapters["retrieval"](question, settings))

    def check(self):
        self.retrieve("check")
        return self.adapters["infrastructure"](self.cfg)

    def run(self, question, tool=None):
        with self.lock:
            start = time.monotonic()
            self.requests += 1
            self.route = []
            try:
                result = self._execute(question, tool)
            except Exception:
                result = {"status": "error", "reason": "adapter_failure"}
            result["trace"] = uuid.uuid4().hex
            event = self.adapters["observability"](
                result["trace"], result["status"], self.model, start, self.remote_calls
            )
            event["route"] = self.route
            self.adapters["storage"](self.cfg["operations"]["audit"], event)
            return result

    def _execute(self, question, tool):
        p, ops = self.cfg["policy"], self.cfg["operations"]
        a = self.adapters
        if not a["finops"]("requests", self.requests - 1, ops):
            return {"status": "blocked", "reason": "request_limit"}
        if not a["security"](question, p, "input"):
            return {"status": "blocked", "reason": "input_policy"}
        if tool is not None and (not isinstance(tool, str) or tool not in p["tools"]):
            return {"status": "blocked", "reason": "tool_policy"}

        def respond(docs):
            if not docs and p["require_sources"]:
                return {"status": "abstain", "reason": "no_sources"}

            def call(name):
                if name not in (self.model, "extractive"):
                    raise ValueError("unapproved route")
                if name not in ("extractive", "first"):
                    if not a["finops"]("remote_calls", self.remote_calls, ops):
                        raise BudgetExceeded
                    self.remote_calls += 1
                self.route.append(name)
                return a["serving"](self.reg.models[name], question, docs, self.cfg["model"])

            if tool is not None:
                answer = a["tools"](self.reg.tools[tool], question, docs)
            else:
                try:
                    answer = a["gateway"](call, self.model)
                except BudgetExceeded:
                    return {"status": "blocked", "reason": "model_budget"}
                if not a["validation"](answer, docs):
                    return {"status": "abstain", "reason": "insufficient_evidence"}
            if not a["security"](answer, p, "output"):
                return {"status": "blocked", "reason": "output_policy"}
            return a["experience"](answer, docs)

        return a["orchestration"](question, self.retrieve, respond)


class BudgetExceeded(Exception):
    pass
