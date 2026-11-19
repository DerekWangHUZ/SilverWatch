"""云端演示重放运行器：把合成剧本经标准 Ingest API 推流上云。

- 与真机链路完全一致：HTTPS Ingest + Device Token + 幂等信封（source="replay"）；
- simulate_outage=true 时事件先落内存缓冲（模拟桥端 Outbox），
  场景结束后按 (boot_id, evt_seq) 序一次性补传（replayed_after_outage=true）；
- Redis 计数锁限制并发运行数。
"""
import asyncio
import logging
import time
from datetime import timedelta

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.core.redis import get_redis
from app.core.timeutil import TZ_CN
from app.db.base import session_scope
from app.models.entities import Device
from replay.scenarios import RATE_HZ, Scenario, generate_frames

logger = logging.getLogger(__name__)

DEVICE_ID = "bs-replay01"
_runs: dict[str, dict] = {}


def _iso(dt) -> str:
    return dt.isoformat(timespec="milliseconds")


def _envelope(kind: str, boot_id: int, device_ts_ms: int, occurred_at: str,
              body: dict, replayed: bool = False) -> dict:
    env = {
        "v": 1,
        "kind": kind,
        "device_id": DEVICE_ID,
        "boot_id": boot_id,
        "source": "replay",
        "device_ts_ms": device_ts_ms,
        "occurred_at": occurred_at,
        "time_quality": "estimated",
        "body": body,
    }
    if replayed:
        env["bridge_observed_at"] = occurred_at
    return env


def _event_body(boot_id: int, evt_seq: int, event_type: str, payload: dict,
                replayed: bool) -> dict:
    return {
        "event_id": f"{DEVICE_ID}:{boot_id}:{evt_seq}",
        "evt_seq": evt_seq,
        "type": event_type,
        "replayed_after_outage": replayed,
        "payload": payload,
    }


def _full_payload(event_type: str, extra: dict, frame: dict) -> dict:
    """按 §1.4.2 补全各事件 payload。"""
    if event_type == "fall.suspected":
        return {
            "from_state": extra.get("from_state", "walk"),
            "impact_ts_ms": frame["t_ms"],
            "impact_acc_g": extra.get("impact_acc_g", 3.0),
            "pose_seq": frame["seq"],
        }
    if event_type == "fall.confirmed":
        return {
            "from_state": "fall_pending",
            "impact_ts_ms": extra.get("impact_ts_ms", 0),
            "confirm_ts_ms": frame["t_ms"],
            "confirm_latency_ms": extra.get("confirm_latency_ms", 1517),
            "peak_acc_g": extra.get("peak_acc_g", 3.0),
            "still_window_ms": 1500,
            "still_duration_ms": extra.get("still_duration_ms", 1517),
            "posture_gate": {"status": "disabled", "angle_deg": None},
            "csi": {"mode": "stub", "judge_enabled": False, "variance": 0},
            "local_snapshot": {"triggered": True, "storage": "wearable_psram_only"},
        }
    if event_type == "fall.cancelled":
        return {
            "to_state": extra.get("to_state", "walk"),
            "impact_ts_ms": extra.get("impact_ts_ms", 0),
            "duration_ms": extra.get("duration_ms", 800),
            "peak_acc_g": extra.get("peak_acc_g", 3.0),
            "cancel_reason": extra.get("cancel_reason", "motion_resumed"),
        }
    if event_type == "alarm.cleared":
        return {
            "to_state": extra.get("to_state", "walk"),
            "alarm_duration_ms": extra.get("alarm_duration_ms", 5000),
            "clear_reason": extra.get("clear_reason", "auto_getup"),
            "related_confirmed_event_id": extra.get("related_confirmed_event_id"),
        }
    return dict(extra)


def _telemetry_point(frame_buf: list[dict]) -> dict:
    """5 帧（100ms 桶）→ 1 个 10Hz 保峰数据点。"""
    n = len(frame_buf)
    acc_avg = [sum(f["acc"][i] for f in frame_buf) / n for i in range(3)]
    acc_peak = max((f["acc"][0] ** 2 + f["acc"][1] ** 2 + f["acc"][2] ** 2) ** 0.5 for f in frame_buf)
    gyro_peak = max((f["gyro"][0] ** 2 + f["gyro"][1] ** 2 + f["gyro"][2] ** 2) ** 0.5 for f in frame_buf)
    state = max(f["state"] for f in frame_buf)
    return {
        "offset_ms": 0,
        "acc_g": [round(a, 4) for a in acc_avg],
        "acc_peak_g": round(acc_peak, 4),
        "gyro_peak_dps": round(gyro_peak, 3),
        "csi_var": 0,
        "state": state,
    }


def _telemetry_body(points: list[dict]) -> dict:
    """5 个 10Hz 点（500ms）→ 一批上报（§1.5.2）。"""
    return {"dt_ms": 100, "points": points}


def _clip_body(frames: list[dict], impact_idx: int, confirm_idx: int, event_id: str) -> dict:
    """截取冲击前 5s ~ 确认后 10s 的 50Hz 原始 int16 列式片段。"""
    lo = max(0, impact_idx - 5 * RATE_HZ)
    hi = min(len(frames), confirm_idx + 10 * RATE_HZ)
    rows = []
    for f in frames[lo:hi]:
        rows.append([
            f["t_ms"], f["seq"],
            round(f["acc"][0] * 2048.0), round(f["acc"][1] * 2048.0), round(f["acc"][2] * 2048.0),
            round(f["gyro"][0] * 16.384), round(f["gyro"][1] * 16.384), round(f["gyro"][2] * 16.384),
            0, f["state"],
        ])
    return {
        "event_id": event_id,
        "rate_hz": RATE_HZ,
        "scale": {"acc_lsb_per_g": 2048.0, "gyro_lsb_per_dps": 16.384},
        "impact_index": impact_idx - lo,
        "confirm_index": confirm_idx - lo,
        "columns": ["Timestamp_ms", "Seq", "AccX", "AccY", "AccZ",
                     "GyroX", "GyroY", "GyroZ", "CSI_Variance", "State"],
        "rows": rows,
    }


def start_run(run_id: str, scenario: Scenario, elder_id: str,
              speed: float, simulate_outage: bool, active_key: str) -> None:
    task = asyncio.create_task(
        _replay(run_id, scenario, elder_id, speed, simulate_outage, active_key),
        name=f"demo-run-{run_id}",
    )
    _runs[run_id] = {"task": task, "status": "running"}
    task.add_done_callback(lambda t: _on_done(run_id))


def _on_done(run_id: str) -> None:
    entry = _runs.get(run_id)
    if entry is None:
        return
    if entry["status"] == "running":
        entry["status"] = "finished"
    entry["task"] = None


def get_run_status(run_id: str) -> str | None:
    entry = _runs.get(run_id)
    if entry is None:
        return None
    return entry["status"]


def cancel_run(run_id: str) -> None:
    entry = _runs.get(run_id)
    if entry is None:
        return
    entry["status"] = "cancelled"
    if entry["task"] is not None:
        entry["task"].cancel()


async def _replay(run_id: str, scenario: Scenario, elder_id: str,
                  speed: float, simulate_outage: bool, active_key: str) -> None:
    from datetime import datetime

    s = get_settings()
    headers = {"Authorization": f"Bearer {s.demo_device_token}",
               "Content-Type": "application/json"}
    base = s.public_base_url.rstrip("/") if not s.public_base_url.startswith("asgi") else "asgi://"
    boot_id = int(time.time()) % 100000 + 1

    # 绑定演示设备与老人
    async with session_scope() as session:
        device = (await session.execute(
            select(Device).where(Device.device_id == DEVICE_ID)
        )).scalar_one_or_none()
        if device is not None:
            device.elder_id = elder_id
            await session.commit()

    frames = generate_frames(scenario)
    start_wall = datetime.now(tz=TZ_CN)

    def occ_ms(frame_t_ms: float) -> str:
        """剧本时间按倍速折算为真实墙钟（保证 occurred_at <= received_at）。"""
        return _iso(start_wall + timedelta(milliseconds=frame_t_ms / speed))

    # 事件帧定位
    frame_at: dict[str, int] = {}
    for ev in scenario.events:
        frame_at[ev.type] = min(
            range(len(frames)),
            key=lambda i: abs(frames[i]["t_ms"] / 1000.0 - ev.t_s),
        )

    buffered_events: list[dict] = []
    evt_seq = 0
    confirmed_event_id: str | None = None
    clip_sent = False

    def make_client() -> httpx.AsyncClient:
        if base.startswith("asgi://"):
            # 测试/内嵌模式：不经网络直连本进程当前运行的 ASGI 应用
            from app import main as sw_main
            transport_app = sw_main.active_app or sw_main.app
            return httpx.AsyncClient(
                transport=httpx.ASGITransport(app=transport_app),
                base_url="http://asgi", headers=headers, timeout=10,
            )
        return httpx.AsyncClient(base_url=base, headers=headers, timeout=10)

    async with make_client() as client:
        async def post(path: str, payload: dict) -> None:
            try:
                resp = await client.post(path, json=payload)
                if resp.status_code >= 400:
                    logger.warning("重放上报失败 %s -> %s %s", path, resp.status_code, resp.text[:200])
            except Exception:  # noqa: BLE001
                logger.exception("重放上报异常 %s", path)

        # 首个心跳：设备上线
        await post("/api/v1/ingest/heartbeats", _envelope(
            "status", boot_id, 0, _iso(start_wall),
            {
                "uptime_ms": 0, "state": "walk", "wearable_link": True,
                "frames_ok": 0, "frames_bad": 0, "fpga_ok": True, "oled_ok": True,
                "sd_ok": True, "sd_drop": 0, "csi_mode": "stub",
                "bridge": {"bridge_id": "replay-cloud", "outbox_pending": 0, "rssi_dbm": -46},
            },
        ))

        # 事件构造与发送（按剧本时间与遥测交错，贴近真实链路时序）
        sent_events: set[str] = set()

        async def send_event(ev) -> None:
            nonlocal evt_seq, confirmed_event_id, clip_sent
            evt_seq += 1
            frame = frames[frame_at[ev.type]]
            occurred = occ_ms(frame["t_ms"])
            payload = _full_payload(ev.type, ev.payload_extra, frame)
            if ev.type == "fall.confirmed":
                payload["impact_ts_ms"] = frames[frame_at["fall.suspected"]]["t_ms"]
            if ev.type == "alarm.cleared" and confirmed_event_id:
                payload["related_confirmed_event_id"] = confirmed_event_id
            body = _event_body(boot_id, evt_seq, ev.type, payload, simulate_outage)
            if ev.type == "fall.confirmed":
                confirmed_event_id = body["event_id"]
            envelope = _envelope("event", boot_id, frame["t_ms"], occurred, body,
                                  replayed=simulate_outage)
            if simulate_outage:
                buffered_events.append(envelope)
            else:
                await post("/api/v1/ingest/events", {"items": [envelope]})
                if ev.type == "fall.confirmed" and not clip_sent:
                    clip_body = _clip_body(frames, frame_at["fall.suspected"],
                                           frame_at["fall.confirmed"], confirmed_event_id)
                    clip_occurred = occ_ms(frames[frame_at["fall.suspected"]]["t_ms"])
                    await post("/api/v1/ingest/clips", _envelope(
                        "clip", boot_id, frames[frame_at["fall.suspected"]]["t_ms"],
                        clip_occurred, clip_body,
                    ))
                    clip_sent = True
            sent_events.add(ev.type)

        # 遥测：5 帧 → 1 个 10Hz 点，5 个点（500ms 剧本时间）→ 一批 POST；
        # 事件到期即发；绝对时间轴节流，真实时间精确跟踪 剧本时间/倍速
        frame_buf: list[dict] = []
        point_buf: list[dict] = []
        last_frame_t = 0.0
        loop = asyncio.get_event_loop()
        next_tick = loop.time()
        for i, frame in enumerate(frames):
            frame_buf.append(frame)
            last_frame_t = frame["t_ms"]
            if len(frame_buf) == 5 or i == len(frames) - 1:
                point_buf.append(_telemetry_point(frame_buf))
                frame_buf = []
            if len(point_buf) == 5 or i == len(frames) - 1:
                if point_buf:
                    occurred = occ_ms(last_frame_t - (len(point_buf) - 1) * 100)
                    await post("/api/v1/ingest/telemetry", _envelope(
                        "telemetry", boot_id, last_frame_t, occurred,
                        _telemetry_body(point_buf),
                    ))
                    batch_end_s = last_frame_t / 1000.0
                    for ev in scenario.events:
                        if ev.type not in sent_events and ev.t_s <= batch_end_s + 1e-9:
                            await send_event(ev)
                    point_buf = []
                    next_tick += 0.5 / speed
                    delay = next_tick - loop.time()
                    if delay > 0:
                        await asyncio.sleep(delay)

        # 兜底：剧本结束后补发任何未到期事件
        for ev in scenario.events:
            if ev.type not in sent_events:
                await send_event(ev)

        # 断网补传：恢复后按序一次性补发缓冲事件 + 片段
        if simulate_outage and buffered_events:
            await asyncio.sleep(1.0)
            await post("/api/v1/ingest/events", {"items": buffered_events})
            if confirmed_event_id:
                clip_body = _clip_body(frames, frame_at["fall.suspected"],
                                       frame_at["fall.confirmed"], confirmed_event_id)
                clip_occurred = occ_ms(frames[frame_at["fall.suspected"]]["t_ms"])
                await post("/api/v1/ingest/clips", _envelope(
                    "clip", boot_id, frames[frame_at["fall.suspected"]]["t_ms"],
                    clip_occurred, clip_body,
                ))

    r = get_redis()
    await r.decr(active_key)
