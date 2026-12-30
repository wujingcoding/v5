# V5 容器构建入口。Node 编译前端，uv 按锁文件安装 Python 依赖，运行时仅保留所需文件。
FROM node:22-bookworm-slim AS frontend
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim-bookworm AS dependencies
COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
RUN uv sync --locked --no-dev --no-install-project --python /usr/local/bin/python

FROM python:3.11-slim-bookworm
WORKDIR /app
ENV PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 V5_HOME=/tmp/atlas
COPY --from=dependencies /app/.venv /app/.venv
COPY --from=frontend /web/dist/ frontend/dist/
COPY backend/ backend/
COPY knowledge/ knowledge/
COPY migrations/ migrations/
COPY alembic.ini ./
COPY docker/entrypoint.py docker/entrypoint.py
USER 10001:10001
EXPOSE 8115
ENTRYPOINT ["/app/.venv/bin/python", "docker/entrypoint.py"]
CMD ["serve"]
