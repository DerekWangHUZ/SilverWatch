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
    assert body["accepted"] == ["bs-a1b2c3:42:1"]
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
    assert body["duplicates"] == ["bs-a1b2c3:42:1"]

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
    assert resp.json()["event_id"] == "bs-a1b2c3:42:1"

    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.get("/api/v1/incidents", headers=headers)
        assert resp.json()["items"][0]["has_clip"] is True

        resp = await client.get(
            "/api/v1/incidents/" + resp.json()["items"][0]["incident_id"] + "/clip",
            headers=headers)
        assert resp.status_code == 200
        clip = resp.json()
        # int16 → 物理量换算正确性（输出保留 4 位小数）：307 LSB / 2048 ≈ 0.1499 g
        assert abs(clip["acc_x_g"][0] - 307 / 2048) < 5e-5
        assert abs(clip["acc_y_g"][0] - (2253 / 2048)) < 5e-5
        assert abs(clip["gyro_x_dps"][0] - 983 / 16.384) < 5e-4
        # 合加速度模长
        import math
        expected = math.sqrt((307 / 2048) ** 2 + (2253 / 2048) ** 2 + (1536 / 2048) ** 2)
        assert abs(clip["acc_mag_g"][0] - expected) < 1e-3
        # t_rel_ms 以冲击帧为原点（impact_index=24，片段从 0 ms 起）
        assert clip["t_rel_ms"][0] == -500.0
        assert clip["sample_count"] == 130


async def test_heartbeat_marks_device_online(client):
    hb = {
        "v": 1, "kind": "status", "device_id": "bs-a1b2c3", "boot_id": 42,
        "source": "live", "device_ts_ms": 1840000,
        "occurred_at": "2026-12-03T10:21:12.945+08:00", "time_quality": "anchored",
        "body": {
            "uptime_ms": 1840000, "state": "idle", "wearable_link": True,
            "frames_ok": 91820, "frames_bad": 0, "oled_ok": True,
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
        assert devices["bs-a1b2c3"]["frames_ok"] == 91820
        assert devices["bs-a1b2c3"]["frames_bad"] == 0
        assert devices["bs-replay01"]["online"] is False


async def test_out_of_order_events_wait_for_missing_sequence(client):
    boot = _fixture("event_fall_confirmed.json")
    boot["body"].update({
        "event_id": "bs-a1b2c3:42:1",
        "evt_seq": 1,
        "type": "device.boot",
        "payload": {
            "fw_version": "sw-bs-1.0.0", "wifi_role": "softap", "channel": 6,
            "thresholds": {"impact_g": 3.0, "still_ms": 1500},
            "peripherals": {"oled_ok": True, "sd_ok": True, "sd_file": "-"},
        },
    })
    confirmed = _fixture("event_fall_confirmed.json")
    confirmed["body"].update({"evt_seq": 3, "event_id": "bs-a1b2c3:42:3"})
    cleared = _fixture("event_alarm_cleared.json")
    cleared["body"].update({"evt_seq": 4, "event_id": "bs-a1b2c3:42:4"})

    resp = await client.post("/api/v1/ingest/events",
                             json={"items": [cleared]}, headers=HDRS)
    assert resp.status_code == 200, resp.text
    async with logged_in(client, "caregiver_demo") as headers:
        assert (await client.get("/api/v1/incidents", headers=headers)).json()["items"] == []

    suspected = _suspected(seq=2)
    suspected["body"].update({"event_id": "bs-a1b2c3:42:2", "evt_seq": 2})
    resp = await client.post("/api/v1/ingest/events",
                             json={"items": [boot, suspected, confirmed]}, headers=HDRS)
    assert resp.status_code == 200, resp.text
    async with logged_in(client, "caregiver_demo") as headers:
        incidents = (await client.get("/api/v1/incidents", headers=headers)).json()["items"]
        assert len(incidents) == 1
        assert incidents[0]["edge_status"] == "cleared_auto_getup"


async def test_clip_before_confirmed_event_backfills_incident(client):
    clip = _fixture("clip_fall_lying.json")
    clip["body"]["event_id"] = "bs-a1b2c3:42:1"
    resp = await client.post("/api/v1/ingest/clips", json=clip, headers=HDRS)
    assert resp.status_code == 201, resp.text

    confirmed = _fixture("event_fall_confirmed.json")
    confirmed["source"] = "live"
    confirmed["body"].update({"event_id": "bs-a1b2c3:42:1", "evt_seq": 1})
    resp = await client.post("/api/v1/ingest/events",
                             json={"items": [confirmed]}, headers=HDRS)
    assert resp.status_code == 200, resp.text

    async with logged_in(client, "caregiver_demo") as headers:
        incidents = (await client.get("/api/v1/incidents", headers=headers)).json()["items"]
        assert len(incidents) == 1
        assert incidents[0]["has_clip"] is True
        resp = await client.get(
            "/api/v1/incidents/" + incidents[0]["incident_id"] + "/clip", headers=headers)
        assert resp.status_code == 200


async def test_wearable_link_events_update_device(client):
    def link_event(seq: int, event_type: str, wearable_link: bool) -> dict:
        env = _fixture("event_fall_confirmed.json")
        env["source"] = "live"
        env["body"].update({
            "event_id": f"bs-a1b2c3:42:{seq}",
            "evt_seq": seq,
            "type": event_type,
            "payload": {"last_seq": 100 + seq, "outage_ms": 3200, "alarm_locked": False},
        })
        return env

    boot = _fixture("event_fall_confirmed.json")
    boot["body"].update({
        "event_id": "bs-a1b2c3:42:1", "evt_seq": 1, "type": "device.boot",
        "payload": {
            "fw_version": "sw-bs-1.0.0", "wifi_role": "softap", "channel": 6,
            "thresholds": {}, "peripherals": {},
        },
    })
    lost = link_event(2, "wearable.link_lost", False)
    restored = link_event(3, "wearable.link_restored", True)
    resp = await client.post("/api/v1/ingest/events",
                            json={"items": [boot, lost, restored]}, headers=HDRS)
    assert resp.status_code == 200, resp.text

    async with logged_in(client, "caregiver_demo") as headers:
        devices = {d["device_id"]: d for d in (
            await client.get("/api/v1/devices", headers=headers)).json()["items"]}
        assert devices["bs-a1b2c3"]["wearable_link"] is True


async def test_new_boot_restarts_sequence_watermark(client):
    def event(boot_id: int, seq: int, event_type: str) -> dict:
        env = _fixture("event_fall_confirmed.json")
        env["source"] = "live"
        env["boot_id"] = boot_id
        env["device_ts_ms"] = 2_000_000 + boot_id * 1_000 + seq
        env["occurred_at"] = "2026-12-03T10:21:13.000+08:00"
        env["time_quality"] = "anchored"
        env["body"].update({
            "event_id": f"bs-a1b2c3:{boot_id}:{seq}",
            "evt_seq": seq,
            "type": event_type,
            "replayed_after_outage": False,
        })
        return env

    first = _fixture("event_fall_confirmed.json")
    first["body"].update({"event_id": "bs-a1b2c3:42:1", "evt_seq": 1})
    old_extra = event(42, 2, "fall.cancelled")
    old_extra["body"]["payload"] = {
        "to_state": "idle",
        "impact_ts_ms": 1833050,
        "duration_ms": 1500,
        "peak_acc_g": 3.42,
        "cancel_reason": "motion_resumed",
    }
    await client.post("/api/v1/ingest/events",
                      json={"items": [first, old_extra]}, headers=HDRS)

    new_boot = event(43, 1, "device.boot")
    new_boot["body"]["payload"] = {
        "fw_version": "sw-bs-1.0.0", "wifi_role": "softap", "channel": 6,
        "thresholds": {"impact_g": 3.0, "still_ms": 1500},
        "peripherals": {"oled_ok": True, "sd_ok": True, "sd_file": "-"},
    }
    new_confirmed = event(43, 2, "fall.confirmed")
    resp = await client.post("/api/v1/ingest/events",
                             json={"items": [new_boot, new_confirmed]},
                             headers=HDRS)
    assert resp.status_code == 200, resp.text
    assert resp.json()["accepted"] == ["bs-a1b2c3:43:1", "bs-a1b2c3:43:2"]

    async with logged_in(client, "caregiver_demo") as headers:
        detail = (await client.get("/api/v1/devices/bs-a1b2c3", headers=headers)).json()
        assert detail["last_boot_id"] == 43
        assert detail["last_evt_seq"] == 2
        incidents = (await client.get("/api/v1/incidents", headers=headers)).json()["items"]
        assert len(incidents) == 2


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
