# syntax=docker/dockerfile:1

# --- 1. Build the dashboard --------------------------------------------------
FROM node:22-alpine AS frontend
# pnpm, at the version package.json pins ("packageManager"), through the corepack Node ships with.
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0 PNPM_HOME=/pnpm PATH="/pnpm:$PATH"
RUN corepack enable pnpm
WORKDIR /app/frontend
COPY frontend/package.json frontend/pnpm-lock.yaml ./
# The store lives in a build cache, so rebuilds reuse every downloaded package. A failed
# install is retried twice, so a brief network or DNS hiccup does not fail the build.
RUN --mount=type=cache,id=pnpm-store,target=/pnpm/store \
    pnpm install --frozen-lockfile --store-dir /pnpm/store \
    || (sleep 5 && pnpm install --frozen-lockfile --store-dir /pnpm/store) \
    || (sleep 20 && pnpm install --frozen-lockfile --store-dir /pnpm/store)
COPY frontend/ ./
RUN pnpm run build

# --- 2. Install the backend --------------------------------------------------
FROM python:3.12-slim AS backend
RUN pip install --no-cache-dir "uv>=0.11,<0.12"
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,id=uv-cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project
COPY backend/ ./
RUN --mount=type=cache,id=uv-cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# --- 3. Runtime ----------------------------------------------------------------
FROM python:3.12-slim
COPY --from=backend /opt/venv /opt/venv
COPY --from=backend /app/backend /app/backend
COPY --from=frontend /app/frontend/dist /app/frontend/dist
COPY skills/ /app/skills/
ENV PATH="/opt/venv/bin:$PATH" \
    LT_HOST=0.0.0.0 \
    LT_PORT=8765 \
    LT_DATA_DIR=/data \
    LT_STATIC_DIR=/app/frontend/dist \
    PUID=1000 \
    PGID=1000 \
    PYTHONUNBUFFERED=1
RUN mkdir -p /data
VOLUME ["/data"]
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health', timeout=2)"]
# Starts as root only to fix ./data ownership, then runs as PUID:PGID (see entrypoint.py)
ENTRYPOINT ["python", "-m", "learning_tracker.entrypoint"]
CMD ["serve"]
