"""FastAPI application factory."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.routing import APIRoute

from finance.core.config import get_settings
from finance.core.errors import register_error_handlers
from finance.core.health import HealthStatus, health_check
from finance.core.logging import configure_logging, get_logger
from finance.core.middleware import (
    add_access_log_middleware,
    add_request_id_middleware,
    add_security_headers_middleware,
)


from finance.db.engine import close_db, init_db
from finance.modules.accounts.router import router as accounts_router
from finance.modules.auth.router import router as auth_router
from finance.modules.budgets.router import router as budgets_router
from finance.modules.categories.router import router as categories_router
from finance.modules.imports.router import router as imports_router
from finance.modules.reports.router import router as reports_router
from finance.modules.transactions.router import router as transactions_router
from finance.modules.transfers.router import router as transfers_router
from finance.modules.websocket.router import router as websocket_router


def _generate_unique_id(route: APIRoute) -> str:
    """Generate stable operation IDs from route path and method.

    Format: {tag}_{path_without_slashes}_{method_lower}
    e.g., "auth_post_api_auth_magic_link_post"
    """

    if not isinstance(route, APIRoute):
        return getattr(route, "name", "unknown")

    # Get tag from route (first tag if multiple)
    tag = route.tags[0] if route.tags else "default"

    # Normalize path: remove leading/trailing slashes, replace remaining with underscores
    path = route.path.strip("/").replace("/", "_").replace("{", "").replace("}", "")

    # Handle empty path (root)
    if not path:
        path = "root"

    # route.methods is a set, get first element
    method = next(iter(route.methods)).lower() if route.methods else "get"

    return f"{tag}_{path}_{method}"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    # Startup
    configure_logging()
    init_db()
    logger = get_logger(__name__)
    logger.info("application_startup")
    yield
    # Shutdown
    await close_db()
    logger.info("application_shutdown")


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

    # Add cookie security scheme
    openapi_schema.setdefault("components", {}).setdefault("securitySchemes", {})[
        "cookieAuth"
    ] = {
        "type": "apiKey",
        "in": "cookie",
        "name": "session",
        "description": "Session cookie for authentication",
    }

    # Add global security requirement (can be overridden per route)
    openapi_schema["security"] = [{"cookieAuth": []}]

    # Ensure ErrorResponse schema is in components
    # Since ErrorResponse is not used as a response_model anywhere, we must add it manually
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

    openapi_schema.setdefault("components", {}).setdefault("schemas", {})

    # Inject standard error responses for all operations
    standard_errors = {
        "401": {
            "description": "Unauthorized",
            "content": {
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/ErrorResponse"}
                }
            },
        },
        "403": {
            "description": "Forbidden",
            "content": {
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/ErrorResponse"}
                }
            },
        },
        "404": {
            "description": "Not found",
            "content": {
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/ErrorResponse"}
                }
            },
        },
        "422": {
            "description": "Validation error",
            "content": {
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/ErrorResponse"}
                }
            },
        },
        "429": {
            "description": "Rate limited",
            "content": {
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/ErrorResponse"}
                }
            },
        },
        "500": {
            "description": "Internal server error",
            "content": {
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/ErrorResponse"}
                }
            },
        },
    }

    # Apply to all paths/operations
    for path_item in openapi_schema.get("paths", {}).values():
        for operation in path_item.values():
            if isinstance(operation, dict):
                # Merge standard errors with any existing responses
                existing = operation.get("responses", {})
                merged = {**standard_errors, **existing}
                operation["responses"] = merged

    app.openapi_schema = openapi_schema
    return app.openapi_schema


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="Personal Finance API",
        description="API for personal finance management",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs" if not settings.is_production else None,
        redoc_url="/api/redoc" if not settings.is_production else None,
        openapi_url="/api/openapi.json" if not settings.is_production else None,
        generate_unique_id_function=_generate_unique_id,
    )

    # Request ID middleware (must be first to capture all requests)
    app.add_middleware(add_request_id_middleware)

    # Access log middleware (filters sensitive headers)
    app.add_middleware(add_access_log_middleware)

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_url],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Security headers
    app.add_middleware(add_security_headers_middleware, is_production=settings.is_production)

    # Error handlers
    register_error_handlers(app)

    # Health check
    @app.get("/api/health")
    async def health() -> Response:
        result = await health_check(timeout=2.0)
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

    # Override openapi method to inject custom schema
    def custom_openapi() -> dict[str, Any]:
        return _custom_openapi(app)

    app.openapi = custom_openapi  # type: ignore[method-assign]

    return app


app = create_app()