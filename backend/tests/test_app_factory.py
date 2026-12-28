"""Tests for core.app_factory middleware ordering, settings injection, and lifespan."""

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import status
from fastapi.middleware.cors import CORSMiddleware
from httpx import ASGITransport, AsyncClient

from finance.core.config import Settings, clear_settings_cache
from finance.core.errors import NotFound
from finance.core.middleware import (
    add_access_log_middleware,
    add_request_id_middleware,
    add_security_headers_middleware,
)


@pytest.fixture(autouse=True)
def _base_env(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Ensure required env vars exist for lazy module imports without leaking across tests."""
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/test")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("SECRET_KEY", "a" * 32)
    monkeypatch.setenv("SMTP_HOST", "localhost")
    monkeypatch.setenv("MAIL_FROM", "noreply@example.com")
    monkeypatch.setenv("FRONTEND_URL", "https://app.example.com")
    clear_settings_cache()
    try:
        yield
    finally:
        clear_settings_cache()


def _make_settings(**overrides: Any) -> Settings:
    data: dict[str, Any] = {
        "app_env": "test",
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


def test_middleware_registered_in_expected_execution_order() -> None:
    """Outermost-to-innermost order must be request id -> logging -> security headers -> CORS."""
    from finance.core.app_factory import create_app

    app = create_app(_make_settings())

    actual: list[object] = [m.cls for m in app.user_middleware]
    assert actual == [
        add_request_id_middleware,
        add_access_log_middleware,
        add_security_headers_middleware,
        CORSMiddleware,
    ]


def test_create_app_honors_injected_settings() -> None:
    """Production settings disable OpenAPI docs and bind injected state."""
    from finance.core.app_factory import create_app

    prod_settings = _make_settings(app_env="production")
    app = create_app(prod_settings)

    assert app.state.settings is prod_settings
    assert app.state.engine is None
    assert app.state.redis is None
    assert app.state.arq_pool is None
    assert app.docs_url is None
    assert app.redoc_url is None
    assert app.openapi_url is None


def test_main_reexports_create_app_and_app() -> None:
    import finance.main
    from finance.core.app_factory import create_app

    assert finance.main.create_app is create_app
    assert finance.main.app is not None


async def test_preflight_and_error_responses_pass_through_all_middleware() -> None:
    """OPTIONS preflight and AppError responses carry request id, security, and CORS headers."""
    from finance.core.app_factory import create_app

    settings = _make_settings(app_env="production", frontend_url="https://app.example.com")
    app = create_app(settings)

    @app.get("/api/_test-not-found")
    async def _raise_not_found() -> None:
        raise NotFound("Missing item")

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        preflight = await client.options(
            "/api/_test-not-found",
            headers={
                "Origin": "https://app.example.com",
                "Access-Control-Request-Method": "GET",
                "X-Request-ID": "req-preflight-1",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers["x-request-id"] == "req-preflight-1"
        assert preflight.headers["access-control-allow-origin"] == "https://app.example.com"
        assert preflight.headers["x-content-type-options"] == "nosniff"
        assert preflight.headers["strict-transport-security"].startswith("max-age=")

        err_resp = await client.get(
            "/api/_test-not-found",
            headers={
                "Origin": "https://app.example.com",
                "X-Request-ID": "req-err-1",
            },
        )
        assert err_resp.status_code == 404
        assert err_resp.json() == {
            "error": {"code": "NOT_FOUND", "message": "Missing item", "details": []}
        }
        assert err_resp.headers["x-request-id"] == "req-err-1"
        assert err_resp.headers["access-control-allow-origin"] == "https://app.example.com"
        assert err_resp.headers["x-content-type-options"] == "nosniff"


async def test_lifespan_opens_and_closes_engine_redis_and_arq_pool() -> None:
    """Lifespan initializes engine, Redis, and arq pool and closes all resources on shutdown."""
    from finance.core.app_factory import create_app

    settings = _make_settings()
    app = create_app(settings)

    fake_engine = MagicMock()
    fake_redis = AsyncMock()
    fake_redis.aclose = AsyncMock()
    fake_arq_pool = AsyncMock()
    fake_arq_pool.aclose = AsyncMock()

    with (
        patch("finance.core.app_factory.configure_logging") as mock_configure_logging,
        patch("finance.core.app_factory.configure_telemetry") as mock_configure_telemetry,
        patch("finance.core.app_factory.shutdown_telemetry") as mock_shutdown_telemetry,
        patch("finance.core.app_factory.init_db") as mock_init_db,
        patch("finance.core.app_factory.get_engine", return_value=fake_engine) as mock_get_engine,
        patch("finance.core.app_factory.redis.from_url", return_value=fake_redis) as mock_redis,
        patch(
            "finance.core.app_factory.create_pool", AsyncMock(return_value=fake_arq_pool)
        ) as mock_create_pool,
        patch("finance.core.app_factory.close_all_connections", AsyncMock()) as mock_close_ws,
        patch("finance.core.app_factory.close_ws_redis_client", AsyncMock()) as mock_close_ws_redis,
        patch(
            "finance.core.app_factory.close_event_publisher", AsyncMock()
        ) as mock_close_publisher,
        patch("finance.core.app_factory.close_session_manager", AsyncMock()) as mock_close_sessions,
        patch("finance.core.app_factory.close_db", AsyncMock()) as mock_close_db,
    ):
        async with app.router.lifespan_context(app):
            mock_configure_logging.assert_called_once()
            mock_configure_telemetry.assert_called_once_with(settings=settings)
            mock_init_db.assert_called_once()
            mock_get_engine.assert_called_once()
            mock_redis.assert_called_once_with(
                settings.resolved_redis_url,
                **settings.redis_pool_kwargs(pubsub=True),
            )
            mock_create_pool.assert_awaited_once()
            assert app.state.engine is fake_engine
            assert app.state.redis is fake_redis
            assert app.state.arq_pool is fake_arq_pool

        mock_close_ws.assert_awaited_once_with(
            code=status.WS_1001_GOING_AWAY,
            reason="Server shutting down",
        )
        fake_arq_pool.aclose.assert_awaited_once()
        mock_close_ws_redis.assert_awaited_once()
        mock_close_publisher.assert_awaited_once()
        mock_close_sessions.assert_awaited_once()
        fake_redis.aclose.assert_awaited_once()
        mock_close_db.assert_awaited_once()
        mock_shutdown_telemetry.assert_called_once()
        assert app.state.engine is None
        assert app.state.redis is None
        assert app.state.arq_pool is None


async def test_lifespan_cleans_up_if_arq_pool_startup_fails() -> None:
    """Resources already opened during startup are closed if create_pool fails."""
    from finance.core.app_factory import create_app

    settings = _make_settings()
    app = create_app(settings)

    fake_engine = MagicMock()
    fake_redis = AsyncMock()
    fake_redis.aclose = AsyncMock()

    with (
        patch("finance.core.app_factory.configure_logging"),
        patch("finance.core.app_factory.configure_telemetry"),
        patch("finance.core.app_factory.shutdown_telemetry") as mock_shutdown_telemetry,
        patch("finance.core.app_factory.init_db"),
        patch("finance.core.app_factory.get_engine", return_value=fake_engine),
        patch("finance.core.app_factory.redis.from_url", return_value=fake_redis),
        patch(
            "finance.core.app_factory.create_pool",
            AsyncMock(side_effect=RuntimeError("redis down")),
        ),
        patch("finance.core.app_factory.close_all_connections", AsyncMock()),
        patch("finance.core.app_factory.close_ws_redis_client", AsyncMock()),
        patch("finance.core.app_factory.close_event_publisher", AsyncMock()),
        patch("finance.core.app_factory.close_session_manager", AsyncMock()),
        patch("finance.core.app_factory.close_db", AsyncMock()) as mock_close_db,
        pytest.raises(RuntimeError, match="redis down"),
    ):
        async with app.router.lifespan_context(app):
            pass

    fake_redis.aclose.assert_awaited_once()
    mock_close_db.assert_awaited_once()
    mock_shutdown_telemetry.assert_called_once()
    assert app.state.engine is None
    assert app.state.redis is None
    assert app.state.arq_pool is None


def test_core_deps_resolve_from_app_state_and_fallback() -> None:
    """SettingsDep, RedisDep, and ArqPoolDep read app.state with clean fallbacks."""
    from fastapi import FastAPI
    from starlette.requests import HTTPConnection

    from finance.core.deps import get_arq_pool_dep, get_redis_dep, get_settings_dep

    custom_settings = _make_settings(frontend_url="https://custom.example.com")
    fake_app_redis = MagicMock()
    fake_fallback_redis = MagicMock()
    fake_arq_pool = MagicMock()
    fake_session_manager = MagicMock(redis=fake_fallback_redis)

    app = FastAPI()
    app.state.settings = custom_settings
    app.state.redis = fake_app_redis
    app.state.arq_pool = fake_arq_pool
    conn = HTTPConnection({"type": "http", "app": app, "headers": []})

    assert get_settings_dep(conn) is custom_settings
    assert get_redis_dep(conn, fake_session_manager) is fake_app_redis
    assert get_arq_pool_dep(conn) is fake_arq_pool

    app.state.redis = None
    app.state.arq_pool = None
    assert get_redis_dep(conn, fake_session_manager) is fake_fallback_redis
    assert get_arq_pool_dep(conn) is None


async def test_401_and_429_include_request_id_and_security_headers() -> None:
    """Middleware ordering ensures 401 and 429 error responses get X-Request-Id and security headers."""
    from finance.core.app_factory import create_app
    from finance.core.errors import Unauthorized
    from finance.core.ratelimit import RateLimitExceeded

    settings = _make_settings(app_env="production", frontend_url="https://app.example.com")
    app = create_app(settings)

    @app.get("/api/_test-401")
    async def _raise_401() -> None:
        raise Unauthorized("Not authenticated")

    @app.get("/api/_test-429")
    async def _raise_429() -> None:
        raise RateLimitExceeded(limit=5, window_seconds=3600, retry_after=120)

    expected_security_headers = {
        "x-content-type-options": "nosniff",
        "x-frame-options": "DENY",
        "x-xss-protection": "1; mode=block",
        "referrer-policy": "strict-origin-when-cross-origin",
        "permissions-policy": "geolocation=(), microphone=(), camera=()",
        "strict-transport-security": "max-age=31536000; includeSubDomains",
    }

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp_401 = await client.get(
            "/api/_test-401",
            headers={"Origin": "https://app.example.com"},
        )
        assert resp_401.status_code == 401
        assert resp_401.json()["error"]["code"] == "UNAUTHORIZED"
        assert resp_401.headers.get("x-request-id")
        assert resp_401.headers.get("content-security-policy")
        for header, value in expected_security_headers.items():
            assert resp_401.headers.get(header) == value

        resp_429 = await client.get(
            "/api/_test-429",
            headers={
                "Origin": "https://app.example.com",
                "X-Request-ID": "req-429-check",
            },
        )
        assert resp_429.status_code == 429
        assert resp_429.json()["error"]["code"] == "RATE_LIMITED"
        assert resp_429.headers.get("retry-after") == "120"
        assert resp_429.headers.get("x-request-id") == "req-429-check"
        assert resp_429.headers.get("content-security-policy")
        for header, value in expected_security_headers.items():
            assert resp_429.headers.get(header) == value
