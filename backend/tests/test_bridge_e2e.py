"""device-bridge → backend Ingest 端到端：真实 HttpSink 走 ASGI 路由并落库。

覆盖在线直推与 Outbox 补传两条路径，验证 bridge 产物能通过 Device Token
鉴权、隐私扫描、Pydantic 契约，并驱动工单创建。
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from tests.conftest import logged_in

ROOT = Path(__file__).resolve().parent.parent.parent
BRIDGE_DIR = ROOT / "device-bridge"
DATA_DIR = ROOT / "datasets" / "synthetic"
if str(BRIDGE_DIR) not in sys.path:
    sys.path.insert(0, str(BRIDGE_DIR))

pytest.importorskip("device_bridge", reason="device-bridge 包不可用")

from device_bridge.ingest_client import RecordingSink  # noqa: E402
from device_bridge.outbox import Outbox  # noqa: E402
from device_bridge.replay_engine import ReplayEngine  # noqa: E402

TZ_CN = timezone(timedelta(hours=8))
TOKEN = "dev-token-bs-replay01"
WALL_START = datetime(2026, 12, 3, 10, 0, 0, tzinfo=TZ_CN)


async def test_bridge_online_replay_creates_incident(client):
    sink = RecordingSink()
    engine = ReplayEngine(str(DATA_DIR / "fall_lying.csv"), device_id="bs-replay01", boot_id=4242)
    engine.run(sink, wall_start=WALL_START)

    assert sink.heartbeats and sink.telemetry and sink.clips and sink.events
    for endpoint, payload in sink.sent:
        headers = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}
        resp = await client.post(endpoint, json=payload, headers=headers)
        assert resp.status_code in (200, 201, 204), (endpoint, resp.text)

    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.get("/api/v1/incidents", headers=headers)
        items = resp.json()["items"]
        assert len(items) == 1
        assert items[0]["edge_status"] == "alarming"
        assert items[0]["peak_acc_g"] > 3.0


async def test_bridge_outage_replay_is_idempotent_on_resend(client):
    outbox = Outbox(":memory:")
    engine = ReplayEngine(str(DATA_DIR / "fall_lying.csv"), device_id="bs-replay01", boot_id=4243)
    engine.run(RecordingSink(), simulate_outage=True, outbox=outbox)
    items = outbox.pending()
    assert items

    headers = {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}
    for _round in range(2):
        for item in items:
            resp = await client.post(
                item.endpoint,
                content=item.payload_json.encode("utf-8"),
                headers=headers,
            )
            assert resp.status_code in (200, 201, 204), (item.endpoint, resp.text)

    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.get("/api/v1/incidents", headers=headers)
        assert len(resp.json()["items"]) == 1
    outbox.close()
