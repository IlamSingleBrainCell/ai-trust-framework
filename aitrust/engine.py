import json
import re
import time
import uuid
from threading import RLock
from .plugins import Registry
from .security import Security
from .operations import Operations
from .operations.budget import SpendLimit
from .knowledge import Index, identifier
from .modules.data import validate
from .modules.gateway.managed import Unavailable, usage
from .providers import credential


class Engine:
    """One application instance owns a request budget and a metadata-only audit sink."""
    def __init__(self, cfg, registry=None):
        self.cfg = cfg
        self.security = Security(self)
        self.reg = registry or Registry()
        self.selected, self.adapters = self.reg.bind(cfg)
        self.model = self.selected["models"]
        self.retrieval = self.selected["retrieval"]
        if set(cfg["policy"]["tools"]) - self.reg.tools.keys():
            raise ValueError("unregistered tool")
        managed = self.selected["gateway"] == "managed"
        if managed != (self.model == "managed"):
            raise ValueError("select managed for both model.provider and modules.gateway")
        self.router = self.adapters["gateway"](cfg["routing"]) if managed else None
        if not managed and cfg.get("routing", {}).get("routes"):
            raise ValueError("routes require the managed gateway")
        self.ops = Operations(self)
        self.requests = self.remote_calls = 0
        self.lock = RLock()
        self.index = Index(self) if self.retrieval == "indexed" else None
        self.memory = None
        knowledge = cfg.get("knowledge", {})
        mode = knowledge.get("memory", "off")
        if mode != "off":
            if self.index is None or mode not in self.reg.memories:
                raise ValueError("memory requires indexed retrieval and a registered memory adapter")
            self.memory = self.reg.memories[mode](knowledge)

    def retrieve(self, question):
        if self.index:
            return self.adapters["retrieval"](question, {"index": self.index})
        settings = dict(self.cfg["retrieval"], reader=self.adapters["data"])
        return validate(self.adapters["retrieval"](question, settings))

    def check(self):
        if self.cfg.get("workflow", {}).get("plan"):
            from .agents.plan import validate_plan
            validate_plan(self)
        if self.index:
            self.index.read()
        else:
            self.retrieve("check")
        if self.router:
            for route in self.router.routes.values():
                credential(route)
        return self.adapters["infrastructure"](self.cfg)

    def run(self, question, tool=None, *, session=None):
        if session is not None:
            identifier(session)
            if not self.memory:
                raise ValueError("enable memory before using sessions")
        with self.lock, self.ops.span("aitrust.request") as span:
            start = time.monotonic()
            self.requests += 1
            self.route = []
            self.attempts = []
            try:
                if self.cfg["security"]["enabled"]:
                    if not self.adapters["security"](question, self.cfg["policy"], "input"):
                        result = {"status": "blocked", "reason": "input_policy"}
                    else:
                        question = self.security.clean(question)
                        result = self._execute(question, tool, session)
                else:
                    result = self._execute(question, tool, session)
            except Exception:
                result = {"status": "error", "reason": "adapter_failure"}
            result["trace"] = uuid.uuid4().hex
            event = self.adapters["observability"](
                result["trace"], result["status"], self.model, start, self.remote_calls
            )
            if self.index:
                event["tenant"] = self.index.cfg["tenant"]
                event["knowledge_version"] = next((item["version"] for item in result.get("references", [])), None)
            event["route"] = self.route
            if self.router:
                event["attempts"] = self.attempts
                result["attempts"] = self.attempts
            self.ops.observe(event, result, question, span)
            self.adapters["storage"](self.cfg["operations"]["audit"], event)
            if session and result["status"] == "ok" and tool is None:
                try:
                    self.memory.append(session, question, result["answer"])
                except Exception:
                    result["memory_saved"] = False
            return result

    def _execute(self, question, tool, session=None):
        p, ops = self.cfg["policy"], self.cfg["operations"]
        a = self.adapters
        if not a["finops"]("requests", self.requests - 1, ops):
            return {"status": "blocked", "reason": "request_limit"}
        if not a["security"](question, p, "input"):
            return {"status": "blocked", "reason": "input_policy"}
        if tool is not None and (not isinstance(tool, str) or tool not in p["tools"]):
            return {"status": "blocked", "reason": "tool_policy"}

        def respond(docs):
            if self.cfg["security"]["enabled"]:
                docs = [{k: self.security.clean(v) if k in ("text", "source", "id", "record") else v
                         for k, v in doc.items()} for doc in docs]
                if any(not a["security"](doc["text"], p, "output") for doc in docs):
                    return {"status": "blocked", "reason": "context_policy"}
            if not docs and p["require_sources"]:
                return {"status": "abstain", "reason": "no_sources"}

            def managed_call(name):
                route = self.router.routes[name]
                if not a["finops"]("remote_calls", self.remote_calls, ops):
                    raise BudgetExceeded
                credential(route)
                budget = self.ops.budget
                reservation = budget.reserve(route, question, docs) if budget else None
                self.remote_calls += 1
                self.route.append(name)
                entry = {"route": name, "provider": route["provider"],
                         "status": "error", **usage(route, None, None)}
                self.attempts.append(entry)

                def record(incoming, outgoing):
                    entry.update(usage(route, incoming, outgoing))

                settings = dict(self.cfg["model"], route=route, record_usage=record,
                                max_tokens=self.router.cfg["max_tokens"])
                started = time.monotonic()
                with self.ops.span("aitrust.generation") as generation:
                    try:
                        value = a["serving"](a["models"], question, docs, settings)
                        entry["status"] = "received"
                        return value
                    finally:
                        if budget:
                            budget.settle(reservation, entry["estimated_usd"])
                        if self.ops.cfg["enabled"]:
                            entry["duration_ms"] = round((time.monotonic() - started)*1000)
                        if generation is not None:
                            generation.set_attributes({"langfuse.observation.type": "generation",
                                                       "gen_ai.request.model": route["name"],
                                                       "aitrust.route": name, "aitrust.provider": route["provider"],
                                                       "aitrust.status": entry["status"]})
                            if entry["input_tokens"] is not None:
                                generation.set_attributes({"gen_ai.usage.input_tokens": entry["input_tokens"],
                                                           "gen_ai.usage.output_tokens": entry["output_tokens"]})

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
                    if self.router:
                        chars = len(question) + len(json.dumps(docs, ensure_ascii=False))
                        answer = self.router.dispatch(managed_call, max(1, (chars + 3) // 4))
                    else:
                        answer = a["gateway"](call, self.model)
                except Unavailable:
                    return {"status": "error", "reason": "gateway_unavailable"}
                except SpendLimit:
                    return {"status": "blocked", "reason": "spend_limit"}
                except BudgetExceeded:
                    return {"status": "blocked", "reason": "model_budget"}
                if not a["validation"](answer, docs):
                    return {"status": "abstain", "reason": "insufficient_evidence"}
            if not a["security"](answer, p, "output"):
                return {"status": "blocked", "reason": "output_policy"}
            cleaned = self.security.clean(answer)
            if cleaned != answer and not a["security"](cleaned, p, "output"):
                return {"status": "blocked", "reason": "output_policy"}
            result = a["experience"](cleaned, docs)
            if self.index:
                result["references"] = [{k: d[k] for k in ("id", "record", "chunk", "source", "version")}
                                        for d in docs]
            return result

        def retrieve(query):
            current = self.retrieve(query)
            if not current and session and tool is None:
                prior = self.memory.history(session)
                if prior and re.fullmatch(r"(what about (it|that|this|those|them)|repeat that)[?.!]*",
                                          query.casefold().strip()):
                    previous = prior[-1][0]
                    if a["security"](previous, p, "input"):
                        return self.retrieve(self.security.clean(previous))
            return current

        return a["orchestration"](question, retrieve, respond)


class BudgetExceeded(Exception):
    pass
