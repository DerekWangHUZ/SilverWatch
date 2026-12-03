from device_bridge.envelope import EnvelopeOptions, make_envelope


def test_envelope_fields():
    options = EnvelopeOptions("bs-replay01", 42, "replay", "estimated")
    envelope = make_envelope("event", options, 1234, "2026-12-03T10:21:00.000+08:00",
                             {"event_id": "bs-replay01:42:1"})
    assert envelope["device_id"] == "bs-replay01"
    assert envelope["boot_id"] == 42
    assert envelope["source"] == "replay"
    assert envelope["time_quality"] == "estimated"
    assert set(envelope) == {"v", "kind", "device_id", "boot_id", "source",
                             "device_ts_ms", "occurred_at", "time_quality", "body"}
    assert "bridge_observed_at" not in envelope
