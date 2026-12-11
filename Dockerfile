# syntax=docker/dockerfile:1
# Multi-stage build: stage 1 resolves the locked dependencies with uv,
# stage 2 is a slim runtime with only the virtualenv, running as a non-root user.

FROM ghcr.io/astral-sh/uv:0.13.14 AS uv

# ---------------------------------------------------------------- build
FROM python:3.12-slim AS builder
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# Dependencies first, so code changes don't invalidate this layer.
COPY backend/pyproject.toml backend/uv.lock backend/.python-version ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-default-groups --no-install-project

COPY backend/README.md ./
COPY backend/src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-default-groups --no-editable

# ---------------------------------------------------------------- runtime
FROM python:3.12-slim
ARG GIT_SHA=local
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    GIT_SHA=${GIT_SHA}

RUN useradd --create-home --uid 10001 kibitz
WORKDIR /app
COPY --from=builder --chown=kibitz:kibitz /app/.venv /app/.venv
USER kibitz

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=2)"]
CMD ["uvicorn", "--factory", "kibitz.main:create_app", "--host", "0.0.0.0", "--port", "8000"]
