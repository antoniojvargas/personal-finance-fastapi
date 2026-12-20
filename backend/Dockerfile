# Development Dockerfile for backend
FROM python:3.12-slim AS base

# Install uv from astral-sh
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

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