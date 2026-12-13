"""华为云 RDS MySQL 8.0 / Alembic / ModelArts MaaS 兼容性和鲁棒性测试。"""
import configparser
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from openai import BadRequestError
from sqlalchemy import func, select
from sqlalchemy.dialects import mysql

from app.ai import llm_client
from app.models.entities import TelemetryPoint, utcnow


def test_parse_json_object_variants():
    assert llm_client.parse_json_object('{"severity": "high"}') == {"severity": "high"}
    assert llm_client.parse_json_object('```json\n{"severity": "low"}\n```') == {"severity": "low"}
    assert llm_client.parse_json_object(
        '<think>分析过程</think>\n说明如下：\n{"severity": "critical", "ok": true}\n完毕'
    ) == {"severity": "critical", "ok": True}
    with pytest.raises(ValueError):
        llm_client.parse_json_object("not json")
    with pytest.raises(ValueError):
        llm_client.parse_json_object("[1, 2, 3]")


async def test_chat_json_retries_without_response_format_on_400(monkeypatch):
    calls: list[dict] = []

    class FakeCompletions:
        async def create(self, **kwargs):
            calls.append(dict(kwargs))
            if "response_format" in kwargs:
                req = SimpleNamespace(request=None, status_code=400, headers={})
                raise BadRequestError("unsupported response_format", response=req, body=None)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": true}'))]
            )

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    fake_route = llm_client.ResolvedRoute(
        tier="fast",
        base_url="https://api.modelarts-maas.com/v1",
        api_key="test-key",
        model="DeepSeek-V4.1-Flash-1017",
        timeout_s=4.5,
        provider="api.modelarts-maas.com",
    )
    monkeypatch.setattr(llm_client, "get_client", lambda tier="fast": (fake_client, fake_route))

    raw = await llm_client.chat_json("sys", "usr", tier="fast")
    assert llm_client.parse_json_object(raw) == {"ok": True}
    assert len(calls) == 2
    assert "response_format" in calls[0]
    assert "response_format" not in calls[1]


def test_mysql_dialect_weekly_slot_sql():
    stmt = select(func.count(func.distinct(func.floor(func.unix_timestamp(TelemetryPoint.ts) / 10))))
    compiled = str(stmt.compile(dialect=mysql.dialect()))
    assert "unix_timestamp(" in compiled.lower()
    assert "extract(" not in compiled.lower()


def test_utcnow_is_naive():
    assert utcnow().tzinfo is None


def test_alembic_mysql_offline_sql_and_percent_escaping():
    backend_dir = Path(__file__).resolve().parent.parent
    env_file = backend_dir / "alembic" / "env.py"
    assert env_file.exists()

    cp = configparser.ConfigParser()
    cp.read_dict({"alembic": {}})
    escaped = "mysql+aiomysql://user:p%40ss%23@10.0.0.5:3306/silverwatch".replace("%", "%%")
    cp.set("alembic", "sqlalchemy.url", escaped)
    assert cp.get("alembic", "sqlalchemy.url") == "mysql+aiomysql://user:p%40ss%23@10.0.0.5:3306/silverwatch"

    proc = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        cwd=backend_dir,
        env={
            "PATH": "",
            "SYSTEMROOT": str(Path("C:/Windows")),
            "DATABASE_URL": "mysql://user:p%40ss@127.0.0.1:3306/silverwatch?charset=utf8mb4",
            "LIVE_DEVICE_ID": "bs-27bd59",
        },
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    sql_lower = proc.stdout.lower()
    assert "create table proactive_alerts" in sql_lower
    assert "create table copilot_messages" in sql_lower
    assert "where not exists" not in sql_lower
