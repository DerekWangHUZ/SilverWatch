from device_bridge.outbox import Outbox


def test_enqueue_order_and_dequeue(tmp_path):
    outbox = Outbox(tmp_path / "outbox.db")
    outbox.enqueue(priority=1, boot_id=42, evt_seq=0, endpoint="/clips", payload={"clip": 1})
    outbox.enqueue(priority=0, boot_id=42, evt_seq=1, endpoint="/events", payload={"event": 1})
    outbox.enqueue(priority=0, boot_id=42, evt_seq=2, endpoint="/events", payload={"event": 2})
    items = outbox.pending()
    assert [i.evt_seq for i in items] == [1, 2, 0]
    assert outbox.pending_count() == 3
    outbox.dequeue(items[0].id)
    assert outbox.pending_count() == 2
    outbox.close()


def test_dead_letter(tmp_path):
    outbox = Outbox(tmp_path / "outbox.db")
    outbox.to_dead_letter("/events", {"event": 9}, "SCHEMA_VIOLATION")
    assert outbox.dead_letter_count() == 1
    outbox.close()
