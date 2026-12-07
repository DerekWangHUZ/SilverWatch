"""SQLite Outbox：断网缓存 + 恢复按序补传（§1.8）。"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path


OUTBOX_SCHEMA = """
CREATE TABLE IF NOT EXISTS outbox (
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
CREATE INDEX IF NOT EXISTS idx_outbox_order
    ON outbox(priority, boot_id, evt_seq);
CREATE TABLE IF NOT EXISTS dead_letter (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    endpoint TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


@dataclass
class OutboxItem:
    id: int
    priority: int
    boot_id: int
    evt_seq: int
    endpoint: str
    payload_json: str
    attempts: int


class Outbox:
    def __init__(self, db_path: str | Path) -> None:
        self._conn = sqlite3.connect(str(db_path))
        self._conn.executescript(OUTBOX_SCHEMA)
        self._conn.commit()

    def enqueue(self, priority: int, boot_id: int, evt_seq: int, endpoint: str, payload: dict) -> int:
        cursor = self._conn.execute(
            "INSERT INTO outbox(priority, boot_id, evt_seq, endpoint, payload_json) VALUES (?, ?, ?, ?, ?)",
            (priority, boot_id, evt_seq, endpoint, json.dumps(payload, ensure_ascii=False)),
        )
        self._conn.commit()
        return cursor.lastrowid

    def replace_status(self, boot_id: int, endpoint: str, payload: dict) -> int:
        self._conn.execute(
            "DELETE FROM outbox WHERE priority = 2 AND boot_id = ? AND endpoint = ?",
            (boot_id, endpoint),
        )
        self._conn.commit()
        return self.enqueue(2, boot_id, 0, endpoint, payload)

    def pending(self) -> list[OutboxItem]:
        rows = self._conn.execute(
            "SELECT id, priority, boot_id, evt_seq, endpoint, payload_json, attempts "
            "FROM outbox ORDER BY priority ASC, boot_id ASC, evt_seq ASC"
        ).fetchall()
        return [OutboxItem(*row) for row in rows]

    def pending_count(self) -> int:
        return self._conn.execute("SELECT COUNT(*) FROM outbox").fetchone()[0]

    def dequeue(self, item_id: int) -> None:
        self._conn.execute("DELETE FROM outbox WHERE id = ?", (item_id,))
        self._conn.commit()

    def mark_attempt(self, item_id: int) -> None:
        self._conn.execute("UPDATE outbox SET attempts = attempts + 1 WHERE id = ?", (item_id,))
        self._conn.commit()

    def to_dead_letter(self, endpoint: str, payload: dict, reason: str) -> None:
        self._conn.execute(
            "INSERT INTO dead_letter(endpoint, payload_json, reason) VALUES (?, ?, ?)",
            (endpoint, json.dumps(payload, ensure_ascii=False), reason),
        )
        self._conn.commit()

    def dead_letter_count(self) -> int:
        return self._conn.execute("SELECT COUNT(*) FROM dead_letter").fetchone()[0]

    def close(self) -> None:
        self._conn.close()
