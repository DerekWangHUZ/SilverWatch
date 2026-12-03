import json
from pathlib import Path

from device_bridge.fixture_builder import build_fixtures


DATA_DIR = Path(__file__).resolve().parent.parent.parent / "firmware" / "base_station" / "tools" / "offline_test" / "data"


def test_fixture_generation_and_schema(tmp_path):
    fixtures = build_fixtures(str(DATA_DIR), str(tmp_path))
    expected = {"event_fall_suspected.json", "event_fall_confirmed.json",
                "telemetry_batch_10hz.json", "clip_fall_lying.json"}
    assert expected <= set(fixtures)
    confirmed = json.loads((tmp_path / "event_fall_confirmed.json").read_text(encoding="utf-8"))
    assert confirmed["body"]["payload"]["peak_acc_g"] > 3.0
    assert confirmed["body"]["payload"]["local_snapshot"]["storage"] == "wearable_psram_only"
    clip = json.loads((tmp_path / "clip_fall_lying.json").read_text(encoding="utf-8"))
    assert clip["body"]["rate_hz"] == 50
    assert len(clip["body"]["rows"]) > 100
    assert clip["body"]["columns"][0] == "Timestamp_ms"
