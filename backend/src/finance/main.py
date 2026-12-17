from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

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

    return app


app = create_app()
