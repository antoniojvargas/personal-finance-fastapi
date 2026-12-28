"""FastAPI application factory and lifecycle management."""

from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

import redis.asyncio as redis
from arq import create_pool
from arq.connections import ArqRedis, RedisSettings
from fastapi import FastAPI, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.routing import APIRoute

from finance.core.config import Settings, get_settings
from finance.core.errors import register_error_handlers
from finance.core.event_publisher import close_event_publisher
from finance.core.health import HealthStatus, health_check, liveness_check, readiness_check
from finance.core.logging import configure_logging, get_logger
from finance.core.middleware import (
    add_access_log_middleware,
    add_request_id_middleware,
    add_security_headers_middleware,
)
from finance.core.sessions import close_session_manager
from finance.core.telemetry import (
    configure_telemetry,
    instrument_fastapi_app,
    shutdown_telemetry,
)
from finance.db.engine import close_db, get_engine, init_db
from finance.modules.accounts.router import router as accounts_router
from finance.modules.auth.router import router as auth_router
from finance.modules.budgets.router import router as budgets_router
from finance.modules.categories.router import router as categories_router
from finance.modules.imports.router import router as imports_router
from finance.modules.reports.router import router as reports_router
from finance.modules.transactions.router import router as transactions_router
from finance.modules.transfers.router import router as transfers_router
from finance.modules.websocket.router import close_all_connections
from finance.modules.websocket.router import close_redis_client as close_ws_redis_client
from finance.modules.websocket.router import router as websocket_router


def _generate_unique_id(route: APIRoute) -> str:
    """Generate stable operation IDs from route path and method.

    Format: {tag}_{path_without_slashes}_{method_lower}
    e.g., "auth_post_api_auth_magic_link_post"
    """
    if not isinstance(route, APIRoute):
        return getattr(route, "name", "unknown")

    tag = route.tags[0] if route.tags else "default"
    path = route.path.strip("/").replace("/", "_").replace("{", "").replace("}", "")
    if not path:
        path = "root"

    method = next(iter(route.methods)).lower() if route.methods else "get"
    return f"{tag}_{path}_{method}"


def _custom_openapi(app: FastAPI) -> dict[str, Any]:
    """Generate custom OpenAPI schema with security scheme and error responses."""
    if app.openapi_schema:
        return app.openapi_schema

    openapi_schema = get_openapi(
        title="Personal Finance API",
        version="0.1.0",
        description="API for personal finance management",
        routes=app.routes,
    )

    openapi_schema.setdefault("components", {}).setdefault("securitySchemes", {})["cookieAuth"] = {
        "type": "apiKey",
        "in": "cookie",
        "name": "session",
        "description": "Session cookie for authentication",
    }

    openapi_schema["security"] = [{"cookieAuth": []}]

    openapi_schema.setdefault("components", {}).setdefault("schemas", {})
    openapi_schema["components"]["schemas"].setdefault(
        "ErrorResponse",
        {
            "type": "object",
            "properties": {
                "error": {
                    "type": "object",
                    "properties": {
                        "code": {"type": "string"},
                        "message": {"type": "string"},
                        "details": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "field": {"type": "string", "nullable": True},
                                    "issue": {"type": "string"},
                                },
                                "required": ["issue"],
                                "additionalProperties": False,
                            },
                        },
                    },
                    "required": ["code", "message", "details"],
                    "additionalProperties": False,
                },
            },
            "required": ["error"],
            "additionalProperties": False,
        },
    )

    standard_errors = {
        "401": {
            "description": "Unauthorized",
            "content": {
                "application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}
            },
        },
        "403": {
            "description": "Forbidden",
            "content": {
                "application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}
            },
        },
        "404": {
            "description": "Not found",
            "content": {
                "application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}
            },
        },
        "422": {
            "description": "Validation error",
            "content": {
                "application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}
            },
        },
        "429": {
            "description": "Rate limited",
            "content": {
                "application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}
            },
        },
        "500": {
            "description": "Internal server error",
            "content": {
                "application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}
            },
        },
    }

    for path_item in openapi_schema.get("paths", {}).values():
        for operation in path_item.values():
            if isinstance(operation, dict):
                existing = operation.get("responses", {})
                operation["responses"] = {**standard_errors, **existing}

    app.openapi_schema = openapi_schema
    return app.openapi_schema


def _build_lifespan(
    settings: Settings,
) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    """Build the FastAPI lifespan context managing DB engine, Redis, and arq pool."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        configure_logging()
        logger = get_logger(__name__)

        redis_client: redis.Redis | None = None
        arq_pool: ArqRedis | None = None
        try:
            configure_telemetry(settings=settings)
            init_db()
            app.state.engine = get_engine()

            # Shared with WebSocket Pub/Sub via RedisDep; omit socket_timeout.
            redis_client = redis.from_url(  # type: ignore[no-untyped-call]
                settings.resolved_redis_url,
                **settings.redis_pool_kwargs(pubsub=True),
            )
            app.state.redis = redis_client

            arq_pool = await create_pool(RedisSettings.from_dsn(settings.resolved_redis_url))
            app.state.arq_pool = arq_pool

            logger.info("application_startup")
            yield
        finally:
            # Close resources in reverse startup order so active WebSockets drain before
            # Redis and database connections are torn down.
            await close_all_connections(
                code=status.WS_1001_GOING_AWAY,
                reason="Server shutting down",
            )
            if arq_pool is not None:
                await arq_pool.aclose()
            app.state.arq_pool = None
            await close_ws_redis_client()
            await close_event_publisher()
            await close_session_manager()
            if redis_client is not None:
                await redis_client.aclose()
            app.state.redis = None
            await close_db()
            app.state.engine = None
            logger.info("application_shutdown")
            shutdown_telemetry()

    return lifespan


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    resolved_settings = settings or get_settings()

    app = FastAPI(
        title="Personal Finance API",
        description="API for personal finance management",
        version="0.1.0",
        lifespan=_build_lifespan(resolved_settings),
        docs_url="/api/docs" if not resolved_settings.is_production else None,
        redoc_url="/api/redoc" if not resolved_settings.is_production else None,
        openapi_url="/api/openapi.json" if not resolved_settings.is_production else None,
        generate_unique_id_function=_generate_unique_id,
    )

    app.state.settings = resolved_settings
    app.state.engine = None
    app.state.redis = None
    app.state.arq_pool = None

    # Middleware execution order on each request:
    #   request id -> logging -> security headers -> CORS -> error handlers -> routers
    #
    # Starlette builds the middleware stack in LIFO order: the LAST add_middleware() call wraps
    # the outside of the stack and runs FIRST on incoming requests (and LAST on responses).
    # We register them in reverse order so that:
    #   4. CORS (innermost): short-circuits OPTIONS preflights before routing and attaches
    #      Access-Control-* headers to route and handled-error responses.
    #   3. Security headers: runs outside CORS so every HTTP response (including preflights and
    #      error responses) gets consistent security headers.
    #   2. Access logging: runs inside Request ID so logs capture request_id, final status code,
    #      duration, and response headers (including security and CORS headers).
    #   1. Request ID (outermost): runs first so every downstream log, header, error, and
    #      response carries the correlation x-request-id.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[resolved_settings.frontend_url],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(
        add_security_headers_middleware,
        is_production=resolved_settings.is_production,
    )
    app.add_middleware(add_access_log_middleware)
    app.add_middleware(add_request_id_middleware)

    # Error handlers sit inside user middleware and wrap routers so domain, validation, and
    # rate-limit exceptions return the standard JSON envelope back through the middleware stack.
    register_error_handlers(app)

    # Health check
    @app.get("/api/health")
    async def health() -> Response:
        result = await health_check()
        status_code = 200 if result.status == HealthStatus.HEALTHY else 503

        return Response(
            content=result.model_dump_json(),
            status_code=status_code,
            media_type="application/json",
        )

    @app.get("/api/health/live")
    async def health_live() -> Response:
        result = liveness_check()
        return Response(
            content=result.model_dump_json(),
            status_code=200,
            media_type="application/json",
        )

    @app.get("/api/health/ready")
    async def health_ready() -> Response:
        result = await readiness_check()
        status_code = 200 if result.status == HealthStatus.HEALTHY else 503

        return Response(
            content=result.model_dump_json(),
            status_code=status_code,
            media_type="application/json",
        )

    # Routers
    app.include_router(auth_router)
    app.include_router(accounts_router)
    app.include_router(transactions_router)
    app.include_router(transfers_router)
    app.include_router(categories_router)
    app.include_router(budgets_router)
    app.include_router(imports_router)
    app.include_router(reports_router)
    app.include_router(websocket_router)

    def custom_openapi() -> dict[str, Any]:
        return _custom_openapi(app)

    app.openapi = custom_openapi  # type: ignore[method-assign]

    instrument_fastapi_app(app)

    return app
