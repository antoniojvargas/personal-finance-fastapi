# Development Dockerfile for backend
FROM ghcr.io/astral-sh/uv:0.11.16@sha256:440fd6477af86a2f1b38080c539f1672cd22acb1b1a47e321dba5158ab08864d AS uv

FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a AS base

# Install uv from pinned astral-sh image
COPY --from=uv /uv /uvx /usr/local/bin/

# Set working directory
WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy dependency files first for better layer caching
COPY pyproject.toml uv.lock README.md ./

# Install third-party dependencies in a separate layer for better layer caching
RUN uv sync --frozen --no-dev --no-install-project

# Copy application code
COPY src/ ./src/

# Install the local finance package
RUN uv sync --frozen --no-dev

# Expose port
EXPOSE 3000

# Run with hot reload
CMD ["uv", "run", "uvicorn", "finance.main:app", "--host", "0.0.0.0", "--port", "3000", "--reload"]