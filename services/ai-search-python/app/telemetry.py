from collections.abc import Callable

from fastapi import FastAPI
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from app.config import TelemetrySettings


def setup_telemetry(app: FastAPI, settings: TelemetrySettings) -> Callable[[], None]:
    endpoint = settings.otel_exporter_otlp_traces_endpoint
    if endpoint is None or not endpoint.strip():
        return lambda: None

    provider = TracerProvider(
        resource=Resource(attributes={"service.name": settings.otel_service_name})
    )
    provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint.strip()))
    )
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app, excluded_urls="/health")
    return provider.shutdown
