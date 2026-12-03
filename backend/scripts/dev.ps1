# SilverWatch backend 本地开发一键脚本（Windows PowerShell）
# 用法：在 backend/ 目录下执行  .\scripts\dev.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot\..

if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Write-Host "已从 .env.example 生成 .env（默认 SQLite + fakeredis，零外部依赖）"
}

if (-not (Test-Path .venv)) {
    python -m venv .venv
}
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pip install -e ..\device-bridge

.\.venv\Scripts\python.exe scripts\init_db.py
Write-Host "启动开发服务器：http://127.0.0.1:8000 （API 文档 /docs）"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
