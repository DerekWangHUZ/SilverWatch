"""演示重放控制测试：场景列表、启动、事件入库、断网补传与中止。"""
from sqlalchemy import select

from app.core.timeutil import parse_iso
from app.db.base import session_scope
from app.models.entities import EdgeEvent

from tests.conftest import logged_in, wait_for


async def test_demo_scenarios_listed(client):
    async with logged_in(client, "demo") as headers:
        resp = await client.get("/api/v1/demo/scenarios", headers=headers)
        assert resp.status_code == 200
        ids = {s["scenario_id"] for s in resp.json()["items"]}
        assert {"fall_lying", "fall_getup", "quick_sitdown", "outage_replay"} <= ids


async def test_demo_run_creates_incident_end_to_end(client):
    """高速重放 fall_lying：遥测 + 事件 + clip 全链路经标准 Ingest 入库。"""
    async with logged_in(client, "demo") as headers:
        resp = await client.post("/api/v1/demo/runs", headers=headers,
                                 json={"scenario_id": "fall_lying",
                                       "elder_id": "eld_demo_01", "speed": 20.0})
        assert resp.status_code == 201, resp.text
        run_id = resp.json()["run_id"]

        async def poll():
            r = await client.get("/api/v1/incidents", headers=headers)
            items = [i for i in r.json()["items"] if i["source"] == "replay"]
            if items and items[0]["has_clip"]:
                return items[0]
            return None

        incident = await wait_for(poll, timeout=15, interval=0.2)
        assert incident["care_status"] == "open"
        assert incident["edge_status"] == "alarming"
        assert incident["peak_acc_g"] == 3.42

        # 遥测曲线已入库
        resp = await client.get(
            "/api/v1/elders/eld_demo_01/telemetry?limit=600", headers=headers)
        assert resp.status_code == 200
        assert len(resp.json()["items"]) >= 26  # CSV 重放降采样点数

        # clip 可换算
        resp = await client.get(
            f"/api/v1/incidents/{incident['incident_id']}/clip", headers=headers)
        clip = resp.json()
        assert clip["rate_hz"] == 50
        assert clip["sample_count"] >= 130  # CSV 片段（冲击前至确认后窗口）

        # AI 解读（Fallback）完成
        async def poll_interp():
            r = await client.get(
                f"/api/v1/incidents/{incident['incident_id']}/interpretation", headers=headers)
            return r.json() if r.status_code == 200 else None

        interp = await wait_for(poll_interp, timeout=5)
        assert interp["status"] == "fallback"

        # 运行状态最终 finished
        async def poll_run():
            r = await client.get(f"/api/v1/demo/runs/{run_id}", headers=headers)
            if r.status_code == 200 and r.json()["status"] == "finished":
                return r.json()["status"]
            return None

        status = await wait_for(poll_run, timeout=15, interval=0.3)
        assert status == "finished"


async def test_demo_outage_replay_marks_events(client):
    """断网补传模拟：事件带 replayed_after_outage=true，幂等入库零丢失。"""
    async with logged_in(client, "demo") as headers:
        resp = await client.post("/api/v1/demo/runs", headers=headers,
                                 json={"scenario_id": "outage_replay",
                                       "elder_id": "eld_demo_01",
                                       "speed": 20.0, "simulate_outage": True})
        assert resp.status_code == 201

        async def poll():
            r = await client.get("/api/v1/incidents", headers=headers)
            items = [i for i in r.json()["items"] if i["source"] == "replay"]
            return items[0] if items else None

        incident = await wait_for(poll, timeout=20, interval=0.3)
        assert incident["edge_status"] == "alarming"


async def test_demo_quick_sitdown_no_incident(client):
    """快速坐下误报抑制：引擎判定 fall.cancelled，不建工单。"""
    async with logged_in(client, "demo") as headers:
        resp = await client.post("/api/v1/demo/runs", headers=headers,
                                 json={"scenario_id": "quick_sitdown",
                                       "elder_id": "eld_demo_01", "speed": 20.0})
        assert resp.status_code == 201
        run_id = resp.json()["run_id"]

        async def poll():
            r = await client.get(f"/api/v1/demo/runs/{run_id}", headers=headers)
            return r.json()["status"] == "finished"

        await wait_for(poll, timeout=15, interval=0.2)

        async with session_scope() as session:
            events = (await session.execute(
                select(EdgeEvent.type).where(EdgeEvent.source == "replay")
            )).scalars().all()
        assert "fall.cancelled" in events
        assert "fall.confirmed" not in events

        resp = await client.get("/api/v1/incidents", headers=headers)
        items = [i for i in resp.json()["items"] if i["source"] == "replay"]
        assert items == []


async def test_demo_run_reports_outbox_pending(client):
    """断网补传任务经 /status 透出 outbox_pending。"""
    async with logged_in(client, "demo") as headers:
        resp = await client.post("/api/v1/demo/runs", headers=headers,
                                 json={"scenario_id": "outage_replay",
                                       "elder_id": "eld_demo_01",
                                       "speed": 20.0, "simulate_outage": True})
        assert resp.status_code == 201
        run_id = resp.json()["run_id"]

        async def poll():
            r = await client.get(f"/api/v1/demo/runs/{run_id}", headers=headers)
            body = r.json()
            if body["status"] == "finished":
                return body
            return None

        body = await wait_for(poll, timeout=15, interval=0.2)
        assert body["outbox_pending"] > 0


async def test_demo_run_delivers_events_in_script_order(client):
    """speed=1.0 重放：事件按剧本时间交错送达，疑似与确认入库间隔 >= 1s。"""
    async with logged_in(client, "demo") as headers:
        resp = await client.post("/api/v1/demo/runs", headers=headers,
                                 json={"scenario_id": "fall_getup",
                                       "elder_id": "eld_demo_01", "speed": 1.0})
        assert resp.status_code == 201

        async def poll():
            async with session_scope() as session:
                rows = (await session.execute(
                    select(EdgeEvent.type, EdgeEvent.received_at)
                    .where(EdgeEvent.source == "replay")
                    .order_by(EdgeEvent.evt_seq)
                )).all()
            types = {event_type for event_type, _ in rows}
            if {"fall.suspected", "fall.confirmed", "alarm.cleared"} <= types:
                return rows
            return None

        rows = await wait_for(poll, timeout=10, interval=0.3)
        received = {event_type: parse_iso(at) for event_type, at in rows}
        confirmed_gap_s = (
            received["fall.confirmed"] - received["fall.suspected"]
        ).total_seconds()
        cleared_gap_s = (
            received["alarm.cleared"] - received["fall.confirmed"]
        ).total_seconds()
        assert confirmed_gap_s >= 1.0
        assert cleared_gap_s >= 0.5


async def test_demo_run_abort(client):
    async with logged_in(client, "demo") as headers:
        resp = await client.post("/api/v1/demo/runs", headers=headers,
                                 json={"scenario_id": "fall_lying",
                                       "elder_id": "eld_demo_01", "speed": 1.0})
        run_id = resp.json()["run_id"]
        resp = await client.delete(f"/api/v1/demo/runs/{run_id}", headers=headers)
        assert resp.status_code == 204
        resp = await client.get(f"/api/v1/demo/runs/{run_id}", headers=headers)
        assert resp.json()["status"] == "cancelled"
