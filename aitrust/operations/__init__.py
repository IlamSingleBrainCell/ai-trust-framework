"""Opt-in telemetry. Budget enforcement stays independent of exporter delivery."""
import json
import os
import time
from collections import defaultdict, deque
from contextlib import nullcontext
from statistics import mean, pstdev
from urllib.request import ProxyHandler, Request, build_opener

from ..security.services import NoRedirect, validate_url
from .budget import Budget


class Operations:
    def __init__(self, engine):
        self.cfg = cfg = engine.cfg["telemetry"]
        self.metrics = self.traces = self.budget = self.webhook = None
        self.last = {}
        self.samples = defaultdict(lambda: deque(maxlen=cfg["window"]))
        if not cfg["enabled"]:
            if any(cfg[k] for k in ("metrics", "otlp_url", "langfuse", "capture_content", "webhook", "daily_budget_usd")):
                raise ValueError("enable telemetry to apply operational controls")
            return
        if not 2 <= cfg["window"] <= 10000 or cfg["metrics_port"] > 65535:
            raise ValueError("invalid telemetry window or port")
        if cfg["capture_content"] and not (cfg["langfuse"] and engine.cfg["security"]["enabled"]
                                           and not cfg["otlp_url"]):
            raise ValueError("content requires secure mode and a dedicated Langfuse exporter")
        if cfg["daily_budget_usd"]:
            self.budget = Budget(engine, cfg["daily_budget_usd"])
        if cfg["webhook"]:
            self.webhook = os.environ["AITRUST_ALERT_URL"]
            validate_url(self.webhook)
        if cfg["metrics"]:
            from .metrics import Metrics
            self.metrics = Metrics()
        if cfg["langfuse"] or cfg["otlp_url"]:
            from .tracing import Traces
            self.traces = Traces(cfg)

    def span(self, name):
        return self.traces.span(name) if self.traces else nullcontext()

    def parent(self, header):
        return self.traces.parent(header) if self.traces and header else nullcontext()

    def detect(self, event, reason):
        cfg = self.cfg
        alerts = []
        if event["status"] == "error":
            alerts.append("request_error")
        if reason in ("model_budget", "spend_limit", "request_limit"):
            alerts.append(reason)
        if event["duration_ms"] >= cfg["slow_ms"]:
            alerts.append("slow_request")
        for item in event.get("attempts", []):
            if item["estimated_usd"] is None:
                alerts.append("unknown_cost")
                continue
            samples = self.samples[item["route"]]
            cost = float(item["estimated_usd"])
            if len(samples) == samples.maxlen and cost > mean(samples) + cfg["sigma"]*pstdev(samples):
                alerts.append("cost_spike")
            samples.append(cost)
        return sorted(set(alerts))

    def notify(self, event):
        now = time.monotonic()
        due = [k for k in event["alerts"] if k not in self.last or
               now - self.last[k] >= self.cfg["cooldown_seconds"]]
        if not self.webhook or not due:
            return
        self.last.update(dict.fromkeys(due, now))
        payload = {"trace": event["trace"], "alerts": due, "status": event["status"]}
        try:
            request = Request(self.webhook, json.dumps(payload).encode(), {"Content-Type": "application/json"})
            with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=2) as response:
                event["webhook"] = "sent" if 200 <= response.status < 300 else "failed"
        except Exception:
            event["webhook"] = "failed"

    def observe(self, event, result, question, span):
        if not self.cfg["enabled"]:
            return
        event["alerts"] = self.detect(event, result.get("reason"))
        self.notify(event)
        if self.metrics:
            self.metrics.observe(event)
        if span is not None:
            event["trace_id"] = format(span.get_span_context().trace_id, "032x")
            span.set_attributes({"aitrust.request_id": event["trace"], "aitrust.status": result["status"],
                                 "aitrust.model": event["model"]})
            if result["status"] == "error":
                from opentelemetry.trace import StatusCode
                span.set_status(StatusCode.ERROR)
            if self.cfg["capture_content"] and result["status"] == "ok":
                span.set_attributes({"langfuse.observation.input": question,
                                     "langfuse.observation.output": result["answer"]})
