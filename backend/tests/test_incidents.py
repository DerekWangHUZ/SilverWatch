"""双轨工单状态机、幂等流转、角色隔离与时间线测试。"""
import json
from pathlib import Path

from tests.conftest import device_headers, logged_in

FIXTURES = Path(__file__).resolve().parent.parent.parent / "docs" / "contracts" / "fixtures"
TOKEN = "dev-token-bs-a1b2c3"
HDRS = device_headers(TOKEN)


async def _create_incident(client) -> str:
    item = json.loads((FIXTURES / "event_fall_confirmed.json").read_text(encoding="utf-8"))
    resp = await client.post("/api/v1/ingest/events", json={"items": [item]}, headers=HDRS)
    assert resp.status_code == 200
    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.get("/api/v1/incidents", headers=headers)
        return resp.json()["items"][0]["incident_id"], headers


async def test_care_status_flow_and_invalid_transition(client):
    incident_id, headers = await _create_incident(client)

    # open -> acknowledged -> dispatched -> resolved
    for action in ("ack", "dispatch", "resolve"):
        resp = await client.post(
            f"/api/v1/incidents/{incident_id}/actions",
            json={"action": action, "note": f"step {action}"}, headers=headers)
        assert resp.status_code == 200, resp.text
        assert resp.json()["care_status"] == {
            "ack": "acknowledged", "dispatch": "dispatched", "resolve": "resolved",
        }[action]

    # 终态后再流转：409
    resp = await client.post(
        f"/api/v1/incidents/{incident_id}/actions",
        json={"action": "ack", "note": ""}, headers=headers)
    assert resp.status_code == 409
    assert resp.json()["code"] == "INVALID_STATE_TRANSITION"


async def test_idempotency_key_prevents_duplicate_actions(client):
    incident_id, headers = await _create_incident(client)
    key = "idem-0001"

    r1 = await client.post(f"/api/v1/incidents/{incident_id}/actions",
                           json={"action": "ack", "note": "first"},
                           headers={**headers, "Idempotency-Key": key})
    r2 = await client.post(f"/api/v1/incidents/{incident_id}/actions",
                           json={"action": "ack", "note": "first"},
                           headers={**headers, "Idempotency-Key": key})
    assert r1.status_code == r2.status_code == 200
    assert r1.json()["action_record"]["action_id"] == r2.json()["action_record"]["action_id"]
    assert r2.json()["care_status"] == "acknowledged"  # 第二次不推进状态


async def test_family_cannot_act_and_is_isolated(client):
    incident_id, _ = await _create_incident(client)  # eld_demo_02 的设备

    async with logged_in(client, "family_demo") as headers:  # 只绑定 eld_demo_01
        resp = await client.post(
            f"/api/v1/incidents/{incident_id}/actions",
            json={"action": "ack", "note": ""}, headers=headers)
        assert resp.status_code == 403  # family 不可流转

        resp = await client.get(f"/api/v1/incidents/{incident_id}", headers=headers)
        assert resp.status_code == 404  # 越权访问他人老人工单 → 404

        resp = await client.get("/api/v1/incidents", headers=headers)
        assert resp.json()["items"] == []  # 列表强制过滤


async def test_timeline_metrics_present(client):
    incident_id, headers = await _create_incident(client)
    resp = await client.get(f"/api/v1/incidents/{incident_id}/timeline", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["metrics"]["edge_confirm_latency_ms"] == 1517
    assert data["metrics"]["edge_to_cloud_ingest_ms"] is not None
    events = [e["event"] for e in data["entries"]]
    assert "fall.confirmed" in events
    assert "incident.created" in events


async def test_demo_role_readonly(client):
    incident_id, _ = await _create_incident(client)
    async with logged_in(client, "demo") as headers:
        resp = await client.get("/api/v1/incidents", headers=headers)
        assert resp.status_code == 200  # 只读浏览允许
        resp = await client.post(
            f"/api/v1/incidents/{incident_id}/actions",
            json={"action": "ack", "note": ""}, headers=headers)
        assert resp.status_code == 403  # 演示角色不可流转工单
