"""AI 健康周报：Fallback、LLM 正常路径、权限、周期去重与空历史。"""
import json
from datetime import datetime, timezone

from sqlalchemy import func, select

from app.ai import weekly
from app.core.timeutil import TZ_CN, now_iso
from app.db.base import session_scope
from app.models.entities import EdgeEvent, Incident, Report
from tests.conftest import logged_in


async def test_weekly_fallback_when_llm_missing(client):
    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.get(
            "/api/v1/elders/eld_demo_01/report?period=last_7d", headers=headers
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "fallback"
    content = body["content"]
    assert set(content) == {
        "summary", "risk_level", "fall_count", "near_miss_count",
        "activity_trend", "recommendations", "family_summary", "model_meta",
        "precursor_findings", "knowledge_citations", "proactive_risk_score",
    }
    assert content["model_meta"]["is_fallback"] is True
    assert content["risk_level"] in ("low", "medium", "high", "critical")
    assert content["recommendations"]


async def test_weekly_api_uses_current_period(client):
    await weekly.generate_report(
        "eld_demo_01", weekly.rolling_period(end_offset_days=1)
    )
    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.get(
            "/api/v1/elders/eld_demo_01/report?period=last_7d", headers=headers
        )
    assert resp.status_code == 200, resp.text
    assert resp.json()["period_key"] == weekly.rolling_period().key


async def test_weekly_llm_ready_path(client, monkeypatch):
    async def fake_chat_json(system_prompt: str, user_prompt: str, **kwargs) -> str:
        return json.dumps({
            "summary": "近 7 天整体平稳，跌倒 0 次，未确认冲击 0 次，活动趋势稳定。",
            "risk_level": "low",
            "precursor_findings": ["本周日常节律总体平稳"],
            "recommendations": ["保持每日活动", "继续观察步态变化"],
            "family_summary": "本周整体平稳，请继续保持日常问候与规律活动。",
            "cited_kb_ids": [],
        }, ensure_ascii=False)

    monkeypatch.setattr("app.ai.llm_client.chat_json", fake_chat_json)
    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.get(
            "/api/v1/elders/eld_demo_01/report", headers=headers
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "ready"
    assert body["content"]["model_meta"]["is_fallback"] is False
    assert body["content"]["fall_count"] == 0


async def test_weekly_permissions(client):
    async with logged_in(client, "family_demo") as headers:
        resp = await client.get(
            "/api/v1/elders/eld_demo_02/report", headers=headers
        )
    assert resp.status_code == 404


async def test_weekly_period_dedupe(client):
    period = weekly.rolling_period()
    first = await weekly.generate_report("eld_demo_01", period)
    second = await weekly.generate_report("eld_demo_01", period)
    assert first.report_id == second.report_id
    async with session_scope() as session:
        count = (await session.execute(
            select(func.count(Report.id)).where(
                Report.elder_id == "eld_demo_01",
                Report.period_key == period.key,
            )
        )).scalar_one()
    assert count == 1


async def test_weekly_empty_history(client):
    period = weekly.rolling_period()
    report = await weekly.generate_report("eld_demo_02", period)
    assert report.status == "fallback"
    assert report.content["fall_count"] == 0
    assert report.content["near_miss_count"] == 0
    assert report.content["activity_trend"] == "stable"


async def test_weekly_counts_falls_and_near_misses(client):
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    now_cn = datetime.now(TZ_CN).replace(tzinfo=None)
    async with session_scope() as session:
        session.add(Incident(
            incident_id="inc_weekly_1",
            elder_id="eld_demo_02",
            device_id="bs-a1b2c3",
            event_id="bs-a1b2c3:42:1",
            peak_acc_g=3.2,
            created_at=now_utc,
        ))
        for index, event_type in enumerate(
            ["fall.suspected", "fall.suspected", "fall.cancelled"], start=1
        ):
            session.add(EdgeEvent(
                event_id=f"bs-a1b2c3:42:{index}",
                device_id="bs-a1b2c3",
                boot_id=42,
                evt_seq=index,
                type=event_type,
                source="live",
                device_ts_ms=0,
                occurred_at=now_iso(),
                ts=now_cn,
                time_quality="estimated",
                received_at=now_iso(),
                payload={},
            ))
        await session.commit()

    report = await weekly.generate_report("eld_demo_02", weekly.rolling_period())
    assert report.content["fall_count"] == 1
    assert report.content["near_miss_count"] == 1
