"""Ingest 管线契约测试：幂等去重、白名单拦截、事件驱动规则、clip 换算。"""
import json
from pathlib import Path

from tests.conftest import device_headers, logged_in, wait_for

FIXTURES = Path(__file__).resolve().parent.parent.parent / "docs" / "contracts" / "fixtures"
TOKEN = "dev-token-bs-a1b2c3"
HDRS = device_headers(TOKEN)


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _suspected(seq: int = 16) -> dict:
    env = _fixture("event_fall_confirmed.json")
    env["body"].update({
        "event_id": f"bs-a1b2c3:42:{seq}",
        "evt_seq": seq,
        "type": "fall.suspected",
        "payload": {
            "from_state": "walk",
            "impact_ts_ms": 1833050,
            "impact_acc_g": 3.38,
            "pose_seq": 12450,
        },
    })
    return env


async def test_events_batch_accepted_and_incident_created(client):
    resp = await client.post("/api/v1/ingest/events",
                             json={"items": [_fixture("event_fall_confirmed.json")]},
                             headers=HDRS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["accepted"] == ["bs-a1b2c3:42:17"]
    assert body["duplicates"] == [] and body["rejected"] == []

    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.get("/api/v1/incidents", headers=headers)
        items = resp.json()["items"]
        assert len(items) == 1
        inc = items[0]
        assert inc["care_status"] == "open"
        assert inc["edge_status"] == "alarming"
        assert inc["peak_acc_g"] == 3.42
        assert inc["confirm_latency_ms"] == 1517


async def test_duplicate_events_idempotent(client):
    item = _fixture("event_fall_confirmed.json")
    for _ in range(2):
        resp = await client.post("/api/v1/ingest/events",
                                 json={"items": [item]}, headers=HDRS)
        assert resp.status_code == 200
    body = resp.json()
    assert body["accepted"] == []
    assert body["duplicates"] == ["bs-a1b2c3:42:17"]

    # 幂等去重：重复上报不产生第二个工单
    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.get("/api/v1/incidents", headers=headers)
        assert len(resp.json()["items"]) == 1


async def test_schema_violation_rejected(client):
    item = _fixture("event_fall_confirmed.json")
    item["body"]["event_id"] = "bs-a1b2c3:42:99"
    item["body"]["evt_seq"] = 99
    item["body"]["secret_photo_base64"] = "AAAA"  # 白名单外字段
    resp = await client.post("/api/v1/ingest/events",
                             json={"items": [item]}, headers=HDRS)
    assert resp.status_code == 200
    rejected = resp.json()["rejected"]
    assert len(rejected) == 1
    assert rejected[0]["code"] in ("SCHEMA_VIOLATION", "PRIVACY_VIOLATION")


async def test_fall_suspected_never_creates_incident(client):
    resp = await client.post("/api/v1/ingest/events",
                             json={"items": [_suspected()]}, headers=HDRS)
    assert resp.status_code == 200
    assert resp.json()["accepted"] == ["bs-a1b2c3:42:16"]

    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.get("/api/v1/incidents", headers=headers)
        assert resp.json()["items"] == []  # 严禁误读为已跌倒


async def test_alarm_cleared_updates_edge_status_only(client):
    await client.post("/api/v1/ingest/events",
                      json={"items": [_fixture("event_fall_confirmed.json")]}, headers=HDRS)
    await client.post("/api/v1/ingest/events",
                      json={"items": [_fixture("event_alarm_cleared.json")]}, headers=HDRS)

    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.get("/api/v1/incidents", headers=headers)
        inc = resp.json()["items"][0]
        assert inc["edge_status"] == "cleared_auto_getup"
        assert inc["care_status"] == "open"  # 不自动关单


async def test_invalid_device_token_rejected(client):
    resp = await client.post("/api/v1/ingest/events",
                             json={"items": [_fixture("event_fall_confirmed.json")]},
                             headers=device_headers("wrong-token"))
    assert resp.status_code == 422
    assert resp.json()["code"] == "DEVICE_AUTH_FAILED"


async def test_telemetry_stored_and_clip_converted(client):
    # 先建单（clip 关联 incident）
    await client.post("/api/v1/ingest/events",
                      json={"items": [_fixture("event_fall_confirmed.json")]}, headers=HDRS)

    resp = await client.post("/api/v1/ingest/telemetry",
                            json=_fixture("telemetry_batch_10hz.json"), headers=HDRS)
    assert resp.status_code == 204

    resp = await client.post("/api/v1/ingest/clips",
                            json=_fixture("clip_fall_lying.json"), headers=HDRS)
    assert resp.status_code == 201, resp.text
    assert resp.json()["event_id"] == "bs-a1b2c3:42:17"

    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.get("/api/v1/incidents", headers=headers)
        assert resp.json()["items"][0]["has_clip"] is True

        resp = await client.get(
            "/api/v1/incidents/" + resp.json()["items"][0]["incident_id"] + "/clip",
            headers=headers)
        assert resp.status_code == 200
        clip = resp.json()
        # int16 → 物理量换算正确性（输出保留 4 位小数）：102 LSB / 2048 ≈ 0.0498 g
        assert abs(clip["acc_x_g"][0] - 102 / 2048) < 5e-5
        assert abs(clip["acc_y_g"][0] - (-245 / 2048)) < 5e-5
        assert abs(clip["gyro_x_dps"][0] - 12 / 16.384) < 5e-4
        # 合加速度模长
        import math
        expected = math.sqrt((102 / 2048) ** 2 + (245 / 2048) ** 2 + (2028 / 2048) ** 2)
        assert abs(clip["acc_mag_g"][0] - expected) < 1e-3
        # t_rel_ms 以冲击帧为原点（fixture 仅 3 行，impact_index=250 钳位到末帧）
        assert clip["t_rel_ms"][0] == -40.0
        assert clip["sample_count"] == 3


async def test_heartbeat_marks_device_online(client):
    hb = {
        "v": 1, "kind": "status", "device_id": "bs-a1b2c3", "boot_id": 42,
        "source": "live", "device_ts_ms": 1840000,
        "occurred_at": "2026-12-03T10:21:12.945+08:00", "time_quality": "anchored",
        "body": {
            "uptime_ms": 1840000, "state": "idle", "wearable_link": True,
            "frames_ok": 91820, "frames_bad": 0, "fpga_ok": True, "oled_ok": True,
            "sd_ok": True, "sd_drop": 0, "csi_mode": "stub",
            "bridge": {"bridge_id": "gw-lab-01", "outbox_pending": 0, "rssi_dbm": -46},
        },
    }
    resp = await client.post("/api/v1/ingest/heartbeats", json=hb, headers=HDRS)
    assert resp.status_code == 204

    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.get("/api/v1/devices", headers=headers)
        devices = {d["device_id"]: d for d in resp.json()["items"]}
        assert devices["bs-a1b2c3"]["online"] is True
        assert devices["bs-replay01"]["online"] is False


async def test_privacy_value_scan_rejects_lan_address(client):
    item = _fixture("event_fall_confirmed.json")
    item["body"]["event_id"] = "bs-a1b2c3:42:98"
    item["body"]["evt_seq"] = 98
    item["body"]["payload"]["local_snapshot"]["storage"] = "wearable_psram_only"
    # 值级违规：在允许字段中塞入局域网预览地址
    item["body"]["payload"]["posture_gate"]["status"] = "disabled"
    item["device_id"] = "bs-a1b2c3"
    item["occurred_at"] = "http://192.168.4.2/pic"  # occurred_at 是 string，值级扫描应拦截
    resp = await client.post("/api/v1/ingest/events",
                             json={"items": [item]}, headers=HDRS)
    assert resp.status_code == 200
    rejected = resp.json()["rejected"]
    assert len(rejected) == 1
    assert rejected[0]["code"] == "PRIVACY_VIOLATION"
