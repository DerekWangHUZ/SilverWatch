"""gzip 请求体在四类 Ingest 端点均可解码并落库。"""
import gzip
import json
from pathlib import Path

from tests.conftest import device_headers, logged_in

FIXTURES = Path(__file__).resolve().parent.parent.parent / "docs" / "contracts" / "fixtures"
TOKEN = "dev-token-bs-a1b2c3"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


async def _post_gzip(client, endpoint: str, payload: dict):
    headers = {
        **device_headers(TOKEN),
        "Content-Type": "application/json",
        "Content-Encoding": "gzip",
    }
    return await client.post(
        endpoint,
        content=gzip.compress(json.dumps(payload).encode("utf-8")),
        headers=headers,
    )


async def test_gzip_ingest_all_endpoints(client):
    event = _fixture("event_fall_confirmed.json")
    assert (await _post_gzip(
        client, "/api/v1/ingest/events", {"items": [event]}
    )).status_code == 200
    assert (await _post_gzip(
        client, "/api/v1/ingest/telemetry", _fixture("telemetry_batch_10hz.json")
    )).status_code == 204
    assert (await _post_gzip(
        client, "/api/v1/ingest/clips", _fixture("clip_fall_lying.json")
    )).status_code == 201

    heartbeat = {
        "v": 1,
        "kind": "status",
        "device_id": "bs-a1b2c3",
        "boot_id": 42,
        "source": "live",
        "device_ts_ms": 1840000,
        "occurred_at": "2026-12-03T10:21:12.945+08:00",
        "time_quality": "anchored",
        "body": {
            "uptime_ms": 1840000,
            "state": "idle",
            "wearable_link": True,
            "frames_ok": 91820,
            "frames_bad": 0,
            "oled_ok": True,
            "sd_ok": True,
            "sd_drop": 0,
            "csi_mode": "stub",
            "bridge": {
                "bridge_id": "gw-lab-01",
                "outbox_pending": 0,
                "rssi_dbm": -46,
            },
        },
    }
    assert (await _post_gzip(
        client, "/api/v1/ingest/heartbeats", heartbeat
    )).status_code == 204

    async with logged_in(client, "caregiver_demo") as headers:
        incidents = await client.get("/api/v1/incidents", headers=headers)
        assert len(incidents.json()["items"]) == 1
        assert incidents.json()["items"][0]["has_clip"] is True
        points = await client.get(
            "/api/v1/elders/eld_demo_02/telemetry", headers=headers
        )
        assert len(points.json()["items"]) == 1
        device = await client.get("/api/v1/devices/bs-a1b2c3", headers=headers)
        assert device.json()["frames_ok"] == 91820
