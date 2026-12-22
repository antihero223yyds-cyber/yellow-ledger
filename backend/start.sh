#!/usr/bin/env bash
# 云端部署启动脚本（Render 等平台）：先执行数据库迁移，再启动 API 服务
set -euo pipefail

# 云平台会注入 PORT，本地默认 8000
PORT="${PORT:-8000}"

echo "[start] 执行数据库迁移：alembic upgrade head"
alembic upgrade head

echo "[start] 启动 Uvicorn：0.0.0.0:${PORT}"
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT}" --proxy-headers --forwarded-allow-ips='*'
