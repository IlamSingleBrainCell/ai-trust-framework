from prometheus_client import CollectorRegistry, Counter, Histogram, start_http_server


class Metrics:
    def __init__(self):
        self.registry = CollectorRegistry()
        def counter(name, description, *labels):
            return Counter("aitrust_" + name, description, labels, registry=self.registry)
        self.requests = counter("requests", "Engine calls", "status")
        self.duration = Histogram("aitrust_request_seconds", "Engine execution time", registry=self.registry)
        self.attempts = counter("attempts", "Managed model attempts", "provider", "route", "status")
        self.tokens = counter("tokens", "Reported tokens", "provider", "route", "direction")
        self.cost = counter("estimated_usd", "Known estimated spend", "provider", "route")
        self.unknown = counter("unpriced", "Unknown cost attempts", "provider", "route")
        self.alerts = counter("alerts", "Operational alerts", "kind")
        self.failures = counter("webhook_failures", "Failed webhook deliveries")

    def serve(self, port):
        return start_http_server(port, addr="127.0.0.1", registry=self.registry)

    def observe(self, event):
        self.requests.labels(event["status"]).inc()
        self.duration.observe(event["duration_ms"]/1000)
        for item in event.get("attempts", []):
            labels = (item["provider"], item["route"])
            self.attempts.labels(*labels, item["status"]).inc()
            for direction in ("input", "output"):
                value = item[direction+"_tokens"]
                if value is not None:
                    self.tokens.labels(*labels, direction).inc(value)
            if item["estimated_usd"] is None:
                self.unknown.labels(*labels).inc()
            else:
                self.cost.labels(*labels).inc(float(item["estimated_usd"]))
        for name in event["alerts"]:
            self.alerts.labels(name).inc()
        if event.get("webhook") == "failed":
            self.failures.inc()
