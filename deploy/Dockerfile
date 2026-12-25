# ---------------------------------------------------------------------------
# 生产镜像（多阶段）：依赖与源码分离，最终镜像不含构建工具
#   docker build -f deploy/Dockerfile -t popeco:local .
#   docker run --rm -p 8000:8000 --env-file .env popeco:local
# ---------------------------------------------------------------------------
FROM python:3.11-slim AS builder

ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build

RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.lock ./
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --upgrade pip \
 && /opt/venv/bin/pip install -r requirements.lock \
 && /opt/venv/bin/pip check


FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    APP_ENV=prod \
    PORT=8000

RUN apt-get update \
 && apt-get install -y --no-install-recommends curl \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 10001 appuser

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY backend ./backend
COPY frontend ./frontend

# 运行期写入目录（挂载卷时会覆盖，保持目录存在权限正确）
RUN mkdir -p /app/backend/data /app/backend/logs /app/backend/uploads \
             /app/backend/model_cache /app/backend/outputs /app/backend/test_results \
 && chown -R appuser:appuser /app

USER appuser
WORKDIR /app/backend

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=30s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/healthz || exit 1

# 说明：SQLite 单写锁 + 进程内限流目前只支持单 worker；
# 水平扩容（--workers N / 多副本）需先完成 P2 的 PostgreSQL + Redis 迁移。
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
