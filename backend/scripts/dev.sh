#!/usr/bin/env bash
# SilverWatch backend 本地开发一键脚本（Linux/macOS）
# 用法：在 backend/ 目录下执行  ./scripts/dev.sh
set -e
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
    cp .env.example .env
    echo "已从 .env.example 生成 .env（默认 SQLite + fakeredis，零外部依赖）"
fi

if [ ! -d .venv ]; then
    python3 -m venv .venv
fi
./.venv/bin/python -m pip install -e ".[dev]"

./.venv/bin/python scripts/init_db.py
echo "启动开发服务器：http://127.0.0.1:8000 （API 文档 /docs）"
exec ./.venv/bin/python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
