import sqlite3

from device_bridge.outbox import Outbox


def test_outbox_dedupes_same_event(tmp_path):
    outbox = Outbox(tmp_path / "outbox.db")
    for _ in range(3):
        outbox.enqueue(
            0, 42, 1, "/api/v1/ingest/events",
            {"items": [{"body": {"event_id": "bs-test:42:1"}}]},
            dedupe_key="bs-test:42:1",
        )
    assert outbox.pending_count() == 1
    outbox.close()


def test_outbox_uses_absolute_next_retry_time(tmp_path):
    outbox = Outbox(tmp_path / "outbox.db")
    item_id = outbox.enqueue(0, 42, 1, "/events", {"items": []})
    outbox.mark_attempt(item_id, next_retry_at=105.0)
    assert outbox.pending(due_at=100.0) == []
    assert len(outbox.pending(due_at=106.0)) == 1
    outbox.close()


def test_outbox_upgrades_legacy_schema(tmp_path):
    path = tmp_path / "legacy.db"
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE outbox (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            priority INTEGER NOT NULL,
            boot_id INTEGER NOT NULL,
            evt_seq INTEGER NOT NULL DEFAULT 0,
            endpoint TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            attempts INTEGER NOT NULL DEFAULT 0,
            replayed INTEGER NOT NULL DEFAULT 0
        );
        INSERT INTO outbox(priority, boot_id, evt_seq, endpoint, payload_json)
        VALUES (0, 42, 1, '/api/v1/ingest/events', '{"items": []}');
    """)
    conn.commit()
    conn.close()

    outbox = Outbox(path)
    items = outbox.pending()
    assert len(items) == 1
    assert items[0].next_retry_at == 0
    outbox.enqueue(0, 42, 1, "/api/v1/ingest/events", {"items": []},
                   dedupe_key="bs-test:42:1")
    assert outbox.pending_count() == 2
    outbox.close()
