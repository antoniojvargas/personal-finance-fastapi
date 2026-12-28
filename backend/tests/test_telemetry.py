"""Tests for OpenTelemetry setup, exporter selection, log correlation, and arq tracing."""

from __future__ import annotations

import json
import logging
from io import StringIO
from typing import Any

import pytest
import structlog
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.trace.export import ConsoleSpanExporter
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind

from finance.core.config import Settings, clear_settings_cache, get_settings
from finance.core.logging import configure_logging, get_logger
from finance.core.telemetry import (
    build_span_exporter,
    configure_telemetry,
    inject_trace_context,
    instrument_fastapi_app,
    shutdown_telemetry,
    traced_arq_job,
)


def _make_settings(**overrides: Any) -> Settings:
    data: dict[str, Any] = {
        "app_env": "production",
        "log_level": "INFO",
        "database_url": "postgresql+asyncpg://user:pass@localhost:5432/test",
        "redis_url": "redis://localhost:6379/0",
        "secret_key": "a" * 32,
        "smtp_host": "localhost",
        "smtp_port": 1025,
        "smtp_user": "user",
        "smtp_password": "password",
        "mail_from": "noreply@example.com",
        "frontend_url": "https://app.example.com",
    }
    data.update(overrides)
    return Settings(**data)


def test_build_span_exporter_defaults_to_console() -> None:
    assert isinstance(build_span_exporter(None), ConsoleSpanExporter)
    assert isinstance(build_span_exporter(""), ConsoleSpanExporter)
    assert isinstance(build_span_exporter("   "), ConsoleSpanExporter)


def test_build_span_exporter_uses_otlp_when_endpoint_set() -> None:
    exporter = build_span_exporter("http://otel-collector:4318")
    assert isinstance(exporter, OTLPSpanExporter)
    assert exporter._endpoint == "http://otel-collector:4318/v1/traces"

    exporter_full = build_span_exporter("http://otel-collector:4318/v1/traces")
    assert isinstance(exporter_full, OTLPSpanExporter)
    assert exporter_full._endpoint == "http://otel-collector:4318/v1/traces"


def test_otel_settings_loaded_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/test")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("SECRET_KEY", "a" * 32)
    monkeypatch.setenv("SMTP_HOST", "localhost")
    monkeypatch.setenv("MAIL_FROM", "noreply@example.com")
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")
    monkeypatch.setenv("OTEL_SERVICE_NAME", "custom-finance")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://collector:4318")
    clear_settings_cache()
    try:
        settings = get_settings()
        assert settings.otel_service_name == "custom-finance"
        assert settings.otel_exporter_otlp_endpoint == "http://collector:4318"
    finally:
        clear_settings_cache()


def test_structlog_includes_trace_id_and_span_id_when_span_active(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/test")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("SECRET_KEY", "a" * 32)
    monkeypatch.setenv("SMTP_HOST", "localhost")
    monkeypatch.setenv("SMTP_USER", "user")
    monkeypatch.setenv("SMTP_PASSWORD", "password")
    monkeypatch.setenv("MAIL_FROM", "noreply@example.com")
    monkeypatch.setenv("FRONTEND_URL", "https://app.example.com")
    root_logger = logging.getLogger()
    previous_handlers = list(root_logger.handlers)
    clear_settings_cache()
    structlog.reset_defaults()
    structlog.contextvars.clear_contextvars()
    root_logger.handlers.clear()

    exporter = InMemorySpanExporter()
    provider = configure_telemetry(
        _make_settings(otel_service_name="finance-test"),
        exporter=exporter,
    )
    try:
        configure_logging()
        stream = StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(logging.Formatter("%(message)s"))
        root_logger.handlers = [handler]

        logger = get_logger("test.otel")
        logger.info("outside_span")

        tracer = provider.get_tracer("test.otel")
        with tracer.start_as_current_span("active_operation") as span:
            expected_trace_id = format(span.get_span_context().trace_id, "032x")
            expected_span_id = format(span.get_span_context().span_id, "016x")
            logger.info("inside_span")

        handler.flush()
        lines = [json.loads(line) for line in stream.getvalue().splitlines() if line.strip()]
        assert len(lines) == 2

        assert "trace_id" not in lines[0]
        assert lines[1]["trace_id"] == expected_trace_id
        assert lines[1]["span_id"] == expected_span_id
    finally:
        root_logger.handlers = previous_handlers
        shutdown_telemetry()
        clear_settings_cache()


async def test_arq_trace_context_propagates_trace_id() -> None:
    exporter = InMemorySpanExporter()
    provider = configure_telemetry(
        _make_settings(otel_service_name="finance-worker-test"),
        exporter=exporter,
    )
    try:
        tracer = provider.get_tracer("finance.imports")
        with tracer.start_as_current_span(
            "arq.enqueue process_csv_import",
            kind=SpanKind.PRODUCER,
        ) as producer_span:
            carrier = inject_trace_context()
            producer_trace_id = producer_span.get_span_context().trace_id

        assert "traceparent" in carrier

        async with traced_arq_job(
            "process_csv_import",
            {"job_id": "job-123", "job_try": 2},
            trace_context=carrier,
            attributes={"import.job_id": "job-123"},
        ) as consumer_span:
            assert consumer_span.get_span_context().trace_id == producer_trace_id

        spans = exporter.get_finished_spans()
        by_name = {s.name: s for s in spans}
        assert "arq.enqueue process_csv_import" in by_name
        assert "arq.process_csv_import" in by_name
        consumer = by_name["arq.process_csv_import"]
        assert consumer.kind == SpanKind.CONSUMER
        assert consumer.attributes is not None
        assert consumer.attributes["messaging.system"] == "arq"
        assert consumer.attributes["arq.job_id"] == "job-123"
        assert consumer.attributes["arq.job_try"] == 2
        assert consumer.attributes["import.job_id"] == "job-123"
    finally:
        shutdown_telemetry()


async def test_fastapi_instrumentor_records_requests_and_skips_health() -> None:
    exporter = InMemorySpanExporter()
    provider = configure_telemetry(
        _make_settings(otel_service_name="finance-api-test"),
        exporter=exporter,
    )
    try:
        app = FastAPI()

        @app.get("/api/health")
        async def _health() -> dict[str, str]:
            return {"status": "ok"}

        @app.get("/api/ping")
        async def _ping() -> dict[str, str]:
            return {"status": "pong"}

        instrument_fastapi_app(app, tracer_provider=provider)
        # Idempotent double call
        instrument_fastapi_app(app, tracer_provider=provider)

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            assert (await client.get("/api/health")).status_code == 200
            assert (await client.get("/api/ping")).status_code == 200

        provider.force_flush()
        names = [s.name for s in exporter.get_finished_spans()]
        assert any("/api/ping" in name for name in names)
        assert not any("/api/health" in name for name in names)
    finally:
        shutdown_telemetry()
