"""OpenTelemetry tracing setup and instrumentation helpers."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

from opentelemetry import propagate, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
    SpanExporter,
)
from opentelemetry.trace import Span, SpanKind

from finance.core.config import Settings, get_settings

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncEngine

_tracer_provider: TracerProvider | None = None
_redis_instrumented = False
_instrumented_engines: set[int] = set()


def _normalize_otlp_traces_endpoint(endpoint: str) -> str:
    """Ensure OTLP/HTTP endpoint includes the /v1/traces path."""
    cleaned = endpoint.strip().rstrip("/")
    if cleaned.endswith("/v1/traces"):
        return cleaned
    return f"{cleaned}/v1/traces"


def build_span_exporter(otlp_endpoint: str | None) -> SpanExporter:
    """Build OTLP/HTTP exporter when configured, otherwise console exporter."""
    if otlp_endpoint and otlp_endpoint.strip():
        return OTLPSpanExporter(endpoint=_normalize_otlp_traces_endpoint(otlp_endpoint))
    return ConsoleSpanExporter()


def configure_telemetry(
    settings: Settings | None = None,
    *,
    service_name: str | None = None,
    exporter: SpanExporter | None = None,
) -> TracerProvider:
    """Configure the global OpenTelemetry TracerProvider and Redis instrumentation."""
    global _tracer_provider
    if _tracer_provider is not None and exporter is None:
        return _tracer_provider

    resolved_settings = settings or get_settings()
    resolved_service_name = service_name or resolved_settings.otel_service_name
    resource = Resource.create(
        {
            "service.name": resolved_service_name,
            "deployment.environment": resolved_settings.app_env,
        }
    )
    provider = TracerProvider(resource=resource)
    resolved_exporter = exporter or build_span_exporter(
        resolved_settings.otel_exporter_otlp_endpoint
    )
    processor = (
        SimpleSpanProcessor(resolved_exporter)
        if exporter is not None
        else BatchSpanProcessor(resolved_exporter)
    )
    provider.add_span_processor(processor)

    _tracer_provider = provider
    if isinstance(trace.get_tracer_provider(), trace.ProxyTracerProvider):
        trace.set_tracer_provider(provider)
    instrument_redis()
    return provider


def get_tracer(name: str = "finance") -> trace.Tracer:
    """Return a tracer from the configured provider (or current global provider)."""
    if _tracer_provider is not None:
        return _tracer_provider.get_tracer(name)
    return trace.get_tracer(name)


def instrument_fastapi_app(
    app: FastAPI,
    *,
    tracer_provider: TracerProvider | None = None,
) -> None:
    """Instrument a FastAPI application once, excluding the healthcheck endpoint."""
    if getattr(app.state, "_otel_instrumented", False):
        return
    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=tracer_provider or _tracer_provider,
        excluded_urls="/api/health",
    )
    app.state._otel_instrumented = True


def instrument_sqlalchemy_engine(
    engine: AsyncEngine,
    *,
    tracer_provider: TracerProvider | None = None,
) -> None:
    """Instrument an async SQLAlchemy engine once via its underlying sync_engine."""
    sync_engine = engine.sync_engine
    engine_id = id(sync_engine)
    if engine_id in _instrumented_engines:
        return
    SQLAlchemyInstrumentor().instrument(  # type: ignore[no-untyped-call]
        engine=sync_engine,
        tracer_provider=tracer_provider or _tracer_provider,
    )
    _instrumented_engines.add(engine_id)


def instrument_redis() -> None:
    """Instrument redis-py globally once."""
    global _redis_instrumented
    if _redis_instrumented:
        return
    RedisInstrumentor().instrument()  # type: ignore[no-untyped-call]
    _redis_instrumented = True


def shutdown_telemetry() -> None:
    """Flush and shut down the configured TracerProvider."""
    global _tracer_provider
    if _tracer_provider is not None:
        _tracer_provider.shutdown()
        _tracer_provider = None


def inject_trace_context() -> dict[str, str]:
    """Serialize the active W3C trace context for async job propagation."""
    carrier: dict[str, str] = {}
    propagate.inject(carrier)
    return carrier


@asynccontextmanager
async def traced_arq_job(
    job_name: str,
    ctx: object,
    *,
    trace_context: Mapping[str, str] | None = None,
    attributes: Mapping[str, Any] | None = None,
) -> AsyncIterator[Span]:
    """Run an arq job inside a CONSUMER span linked to the enqueuer's trace context."""
    parent_ctx = propagate.extract(trace_context) if trace_context else None
    span_attrs: dict[str, Any] = {
        "messaging.system": "arq",
        "messaging.destination.name": "finance",
        "arq.job_name": job_name,
    }
    if isinstance(ctx, Mapping):
        if "job_id" in ctx:
            span_attrs["arq.job_id"] = str(ctx["job_id"])
        if "job_try" in ctx:
            span_attrs["arq.job_try"] = int(ctx["job_try"])
    if attributes:
        span_attrs.update(attributes)

    tracer = get_tracer("finance.worker")
    with tracer.start_as_current_span(
        f"arq.{job_name}",
        context=parent_ctx,
        kind=SpanKind.CONSUMER,
        attributes=span_attrs,
    ) as span:
        yield span
