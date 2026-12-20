"""Private tracer provider and OTLP/HTTP exporters for trusted destinations."""
import base64
import os
from contextlib import contextmanager

from opentelemetry import context
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import StatusCode
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from requests import Session

from ..security.services import validate_url


class Direct(Session):
    def send(self, request, **kwargs):
        kwargs["allow_redirects"] = False
        response = super().send(request, **kwargs)
        if 300 <= response.status_code < 400:
            raise ValueError("trace endpoint redirected")
        return response


class Traces:
    def __init__(self, cfg):
        self.provider = TracerProvider(resource=Resource.create({"service.name": "ai-trust-framework"}))
        self.tracer = self.provider.get_tracer("aitrust")
        if cfg["otlp_url"]:
            self.add(cfg["otlp_url"], {})
        if cfg["langfuse"]:
            url = os.environ["LANGFUSE_BASE_URL"].rstrip("/")
            public, secret = os.environ["LANGFUSE_PUBLIC_KEY"], os.environ["LANGFUSE_SECRET_KEY"]
            if not public.strip() or not secret.strip():
                raise ValueError("missing Langfuse credentials")
            auth = base64.b64encode(f"{public}:{secret}".encode()).decode()
            self.add(url + "/api/public/otel/v1/traces", {"Authorization": "Basic " + auth})

    def add(self, url, headers):
        validate_url(url)
        session = Direct()
        session.trust_env = False
        exporter = OTLPSpanExporter(endpoint=url, headers=headers, session=session, timeout=3)
        self.provider.add_span_processor(BatchSpanProcessor(exporter))

    @contextmanager
    def parent(self, header):
        ctx = TraceContextTextMapPropagator().extract({"traceparent": header})
        token = context.attach(ctx)
        try:
            yield
        finally:
            context.detach(token)

    def span(self, name):
        return self.tracer.start_as_current_span(name, record_exception=False, set_status_on_exception=False)

    @staticmethod
    def generation(span, route, entry):
        span.set_attributes({"langfuse.observation.type": "generation",
                             "gen_ai.request.model": route["name"],
                             "aitrust.route": entry["route"], "aitrust.provider": entry["provider"],
                             "aitrust.status": entry["status"]})
        if entry["status"] == "error":
            span.set_status(StatusCode.ERROR)
        if entry["input_tokens"] is not None:
            span.set_attributes({"gen_ai.usage.input_tokens": entry["input_tokens"],
                                 "gen_ai.usage.output_tokens": entry["output_tokens"]})
        if entry["estimated_usd"] is not None:
            span.set_attribute("gen_ai.usage.cost", float(entry["estimated_usd"]))
