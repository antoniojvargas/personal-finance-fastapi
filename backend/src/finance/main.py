"""ASGI entrypoint for the Personal Finance API."""

from finance.core.app_factory import create_app

app = create_app()

__all__ = ["app", "create_app"]
