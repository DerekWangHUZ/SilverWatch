"""云端演示重放运行器：device-bridge 重放引擎的薄封装。

引擎（ReplayEngine.run）负责从 CSV 产出标准 Ingest 信封；本模块只负责
分配 boot_id、绑定演示设备与老人、按 speed 节流把信封透传到
/api/v1/ingest/*，并在 simulate_outage 时经 SQLite Outbox 演练断网补传。
对外 /api/v1/demo/* 行为保持不变。
"""
import asyncio
import json
import logging
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.core.redis import get_redis
from app.core.timeutil import TZ_CN
from app.db.base import session_scope
from app.models.entities import Device
from replay.scenarios import REPLAY_DEVICE_ID, Scenario

_BRIDGE_DIR = Path(__file__).resolve().parent.parent.parent / "device-bridge"
if str(_BRIDGE_DIR) not in sys.path:
    sys.path.insert(0, str(_BRIDGE_DIR))

from device_bridge.outbox import Outbox  # noqa: E402
from device_bridge.replay_engine import ReplayEngine  # noqa: E402

logger = logging.getLogger(__name__)

_runs: dict[str, dict] = {}
_OUTBOX_RESUME_DELAY_S = 1.0
_RUN_RETENTION_S = 3600


class _PacedSink:
    """把引擎产出的信封逐条放入队列，由消费者按墙钟节流透传。"""

    def __init__(self) -> None:
        self.queue: asyncio.Queue = asyncio.Queue()
        self._loop = asyncio.get_running_loop()

    def send(self, endpoint: str, payload: dict) -> None:
        if endpoint == "/api/v1/ingest/events":
            items = [(endpoint, {"items": [envelope]}) for envelope in payload["items"]]
        else:
            items = [(endpoint, payload)]
        try:
            for item in items:
                self._loop.call_soon_threadsafe(self.queue.put_nowait, item)
        except RuntimeError:
            pass


def _wall_target_ms(payload: dict, start_wall_ms: float) -> float:
    if payload.get("items"):
        occurred = payload["items"][0]["occurred_at"]
    else:
        occurred = payload.get("occurred_at") or ""
    try:
        occurred_dt = datetime.fromisoformat(occurred)
        offset_ms = (occurred_dt.timestamp() * 1000) - start_wall_ms
    except ValueError:
        logger.warning("信封 occurred_at 无法解析，按 0 偏移立即发送: %r", occurred)
        offset_ms = 0
    return max(0.0, offset_ms)


def _auth_headers() -> dict:
    return {"Authorization": f"Bearer {get_settings().demo_device_token}"}


def _asgi_client() -> httpx.AsyncClient:
    from app import main as sw_main
    transport_app = sw_main.active_app or sw_main.app
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=transport_app),
        base_url="http://asgi",
        headers=_auth_headers(),
        timeout=10,
    )


def _make_client() -> httpx.AsyncClient:
    base = get_settings().public_base_url
    if base.startswith("asgi"):
        return _asgi_client()
    return httpx.AsyncClient(
        base_url=base.rstrip("/"), headers=_auth_headers(), timeout=10,
    )


async def _post(client: httpx.AsyncClient, path: str, payload: dict) -> None:
    try:
        resp = await client.post(path, json=payload)
        if resp.status_code >= 400:
            logger.warning("重放上报失败 %s -> %s %s", path, resp.status_code, resp.text[:200])
    except Exception:  # noqa: BLE001
        logger.exception("重放上报异常 %s", path)


async def _drain(sink: _PacedSink, client: httpx.AsyncClient,
                 start_wall_ms: float, speed: float) -> None:
    loop = asyncio.get_event_loop()
    items: list[tuple[str, dict]] = []
    while True:
        endpoint, payload = await sink.queue.get()
        if endpoint is None:
            break
        items.append((endpoint, payload))
    paced = [item for item in items if item[0] != "/api/v1/ingest/clips"]
    clips = [item for item in items if item[0] == "/api/v1/ingest/clips"]
    paced.sort(key=lambda item: _wall_target_ms(item[1], start_wall_ms))
    real_start_ms = loop.time() * 1000
    for endpoint, payload in [*paced, *clips]:
        script_offset_ms = _wall_target_ms(payload, start_wall_ms)
        target_real_ms = real_start_ms + script_offset_ms / speed
        delay_s = (target_real_ms - loop.time() * 1000) / 1000
        if delay_s > 0:
            await asyncio.sleep(delay_s)
        await _post(client, endpoint, payload)


def start_run(run_id: str, scenario: Scenario, elder_id: str,
              speed: float, simulate_outage: bool, active_key: str) -> None:
    task = asyncio.create_task(
        _replay(run_id, scenario, elder_id, speed, simulate_outage, active_key),
        name=f"demo-run-{run_id}",
    )
    _runs[run_id] = {
        "task": task, "status": "running", "outbox_pending": 0,
        "finished_at": None,
    }
    task.add_done_callback(lambda t: _on_done(run_id))
    _evict_stale_runs()


def _evict_stale_runs() -> None:
    """回收已结束且超过保留期的任务记录，避免长期运行下无限增长。"""
    now = time.monotonic()
    for stale_id in [
        rid for rid, entry in _runs.items()
        if entry["finished_at"] is not None and now - entry["finished_at"] > _RUN_RETENTION_S
    ]:
        del _runs[stale_id]


def _on_done(run_id: str) -> None:
    entry = _runs.get(run_id)
    if entry is None:
        return
    if entry["status"] == "running":
        entry["status"] = "finished"
    entry["task"] = None
    entry["finished_at"] = time.monotonic()


def get_run_status(run_id: str) -> str | None:
    entry = _runs.get(run_id)
    if entry is None:
        return None
    return entry["status"]


def get_run_outbox_pending(run_id: str) -> int:
    entry = _runs.get(run_id)
    if entry is None:
        return 0
    return entry.get("outbox_pending", 0)


def cancel_run(run_id: str) -> None:
    entry = _runs.get(run_id)
    if entry is None:
        return
    entry["status"] = "cancelled"
    if entry["task"] is not None:
        entry["task"].cancel()


async def _bind_device(elder_id: str) -> None:
    async with session_scope() as session:
        device = (await session.execute(
            select(Device).where(Device.device_id == REPLAY_DEVICE_ID)
        )).scalar_one_or_none()
        if device is not None:
            device.elder_id = elder_id
            await session.commit()


async def _replay(run_id: str, scenario: Scenario, elder_id: str,
                  speed: float, simulate_outage: bool, active_key: str) -> None:
    try:
        start_wall = datetime.now(tz=TZ_CN)
        # 单调整数 boot_id：取模回绕会低于设备 last_boot_id，导致整轮
        # 事件被后端当作旧 boot 丢弃，演示不再生成工单。
        boot_id = int(time.time()) % (2**32)
        await _bind_device(elder_id)
        sink = _PacedSink()
        if simulate_outage:

            def _run_with_outbox() -> list[tuple[str, dict]]:
                outbox = Outbox(":memory:")
                engine = _make_engine(scenario, boot_id)
                result = engine.run(
                    None,
                    speed=speed,
                    simulate_outage=True,
                    source="replay",
                    outbox=outbox,
                    wall_start=start_wall,
                )
                items = [
                    (item.endpoint, json.loads(item.payload_json))
                    for item in outbox.pending()
                ]
                outbox.close()
                return items

            queued = await asyncio.to_thread(_run_with_outbox)
            _runs[run_id]["outbox_pending"] = len(queued)
            await asyncio.sleep(_OUTBOX_RESUME_DELAY_S)
            async with _make_client() as client:
                for endpoint, payload in queued:
                    await _post(client, endpoint, payload)
        else:
            engine = _make_engine(scenario, boot_id)
            await asyncio.to_thread(engine.run, sink, speed=speed,
                                    simulate_outage=False, source="replay",
                                    outbox=None, wall_start=start_wall)
            sink.queue.put_nowait((None, None))
            async with _make_client() as client:
                await _drain(sink, client, start_wall.timestamp() * 1000, speed)
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001
        logger.exception("演示重放任务异常 %s", run_id)
    finally:
        try:
            r = get_redis()
            await r.decr(active_key)
        except Exception:  # noqa: BLE001
            logger.exception("演示任务计数回收失败 %s", run_id)


def _make_engine(scenario: Scenario, boot_id: int) -> ReplayEngine:
    return ReplayEngine(
        str(Path(__file__).resolve().parent.parent.parent / "datasets" / "synthetic" / scenario.csv_name),
        device_id=REPLAY_DEVICE_ID,
        boot_id=boot_id,
        bridge_id="replay-cloud",
    )
