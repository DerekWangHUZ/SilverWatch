"""用 backend 的 Pydantic 契约模型校验 bridge 产物（跨包防漂移回归）。

后端 EnvelopeCommon 为 extra="forbid"，任何信封顶层或 body 结构漂移都会
导致整批 Ingest 被拒收；本测试直接以 backend 模型为准绳。
"""

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from device_bridge.ingest_client import RecordingSink
from device_bridge.outbox import Outbox
from device_bridge.replay_engine import ReplayEngine


BACKEND_DIR = Path(__file__).resolve().parent.parent.parent / "backend"
DATA_DIR = Path(__file__).resolve().parent.parent.parent / "datasets" / "synthetic"
TZ_CN = timezone(timedelta(hours=8))

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

pytest.importorskip("app.schemas.ingest", reason="backend 契约模型不可用")

from app.schemas.ingest import (  # noqa: E402
    ClipEnvelope,
    EventsBatch,
    StatusEnvelope,
    TelemetryEnvelope,
)


VALIDATORS = {
    "/api/v1/ingest/events": EventsBatch,
    "/api/v1/ingest/clips": ClipEnvelope,
    "/api/v1/ingest/heartbeats": StatusEnvelope,
    "/api/v1/ingest/telemetry": TelemetryEnvelope,
}


def _validate(endpoint: str, payload: dict) -> None:
    VALIDATORS[endpoint].model_validate(payload)


@pytest.mark.parametrize("csv_name", ["fall_lying.csv", "fall_getup.csv", "bump_walk_sit.csv"])
def test_online_replay_passes_backend_contract(csv_name):
    engine = ReplayEngine(str(DATA_DIR / csv_name), device_id="bs-replay01", boot_id=42)
    sink = RecordingSink()
    engine.run(sink, wall_start=datetime(2026, 12, 3, 10, 0, 0, tzinfo=TZ_CN))
    assert sink.sent
    for endpoint, payload in sink.sent:
        _validate(endpoint, payload)


def test_outage_replay_passes_backend_contract():
    outbox = Outbox(":memory:")
    engine = ReplayEngine(str(DATA_DIR / "fall_lying.csv"), device_id="bs-replay01", boot_id=42)
    engine.run(RecordingSink(), simulate_outage=True, outbox=outbox)
    items = outbox.pending()
    assert items
    for item in items:
        _validate(item.endpoint, json.loads(item.payload_json))
        if item.endpoint.endswith("/events"):
            body = json.loads(item.payload_json)["items"][0]["body"]
            assert body["replayed_after_outage"] is True
    outbox.close()


def test_clip_event_id_matches_confirmed_event():
    engine = ReplayEngine(str(DATA_DIR / "fall_lying.csv"), device_id="bs-replay01", boot_id=42)
    sink = RecordingSink()
    engine.run(sink, wall_start=datetime(2026, 12, 3, 10, 0, 0, tzinfo=TZ_CN))
    confirmed = [
        item["body"]["event_id"]
        for batch in sink.events
        for item in batch["items"]
        if item["body"]["type"] == "fall.confirmed"
    ]
    assert len(confirmed) == 1
    assert sink.clips[0]["body"]["event_id"] == confirmed[0]
