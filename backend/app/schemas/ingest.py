"""边缘 → 云 Ingest 契约模型（§1.3–§1.5）。

隐私最小化硬约束（创新点②）：
- 所有模型 extra="forbid"，等价 JSON Schema additionalProperties: false；
- Ingest 服务层另有显式黑名单扫描（图像/Base64/局域网地址/SSID），双保险。
"""
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field

FORBID = ConfigDict(extra="forbid")


class EnvelopeCommon(BaseModel):
    model_config = FORBID
    v: Literal[1] = 1
    device_id: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    boot_id: int = Field(ge=1)
    source: Literal["live", "replay", "sd_recovery"]
    device_ts_ms: int | None = Field(default=None, ge=0)
    occurred_at: str = Field(min_length=10, max_length=40)
    time_quality: Literal["anchored", "estimated", "unknown"]
    bridge_observed_at: str | None = Field(default=None, max_length=40)


# ---------- 事件 payload（§1.4.2） ----------

class PostureGate(BaseModel):
    model_config = FORBID
    status: Literal["disabled", "passed", "fail_open_uncalibrated"]
    angle_deg: float | None = None


class CsiInfo(BaseModel):
    model_config = FORBID
    mode: Literal["stub", "real"]
    judge_enabled: bool
    variance: int = Field(ge=0)


class LocalSnapshot(BaseModel):
    model_config = FORBID
    triggered: bool
    storage: Literal["wearable_psram_only"]


class FallSuspectedPayload(BaseModel):
    model_config = FORBID
    from_state: Literal["idle", "walk"]
    impact_ts_ms: int = Field(ge=0)
    impact_acc_g: float = Field(gt=0)
    pose_seq: int = Field(ge=0)


class FallCancelledPayload(BaseModel):
    model_config = FORBID
    to_state: Literal["idle", "walk"]
    impact_ts_ms: int = Field(ge=0)
    duration_ms: int = Field(ge=0)
    peak_acc_g: float = Field(gt=0)
    cancel_reason: Literal["pending_timeout_4s", "motion_resumed", "posture_rejected", "csi_rejected"]


class FallConfirmedPayload(BaseModel):
    model_config = FORBID
    from_state: Literal["fall_pending"]
    impact_ts_ms: int = Field(ge=0)
    confirm_ts_ms: int = Field(ge=0)
    confirm_latency_ms: int = Field(ge=0)
    peak_acc_g: float = Field(gt=0)
    still_window_ms: int = Field(ge=0)
    still_duration_ms: int = Field(ge=0)
    posture_gate: PostureGate
    csi: CsiInfo
    local_snapshot: LocalSnapshot


class AlarmClearedPayload(BaseModel):
    model_config = FORBID
    to_state: Literal["idle", "walk"]
    alarm_duration_ms: int = Field(ge=0)
    clear_reason: Literal["auto_getup", "manual_key"]
    related_confirmed_event_id: str | None = None


class WearableLinkPayload(BaseModel):
    model_config = FORBID
    last_seq: int = Field(ge=0)
    outage_ms: int = Field(ge=0)
    alarm_locked: bool


class DeviceBootPayload(BaseModel):
    model_config = FORBID
    fw_version: str
    wifi_role: Literal["softap"]
    channel: int = Field(ge=1, le=14)
    thresholds: dict[str, float]
    peripherals: dict[str, object]


# ---------- 事件信封（按 type 判别联合） ----------

class EventBodyBase(BaseModel):
    model_config = FORBID
    event_id: str = Field(min_length=5, max_length=96)
    evt_seq: int = Field(ge=1)
    replayed_after_outage: bool = False


class FallSuspectedBody(EventBodyBase):
    type: Literal["fall.suspected"]
    payload: FallSuspectedPayload


class FallCancelledBody(EventBodyBase):
    type: Literal["fall.cancelled"]
    payload: FallCancelledPayload


class FallConfirmedBody(EventBodyBase):
    type: Literal["fall.confirmed"]
    payload: FallConfirmedPayload


class AlarmClearedBody(EventBodyBase):
    type: Literal["alarm.cleared"]
    payload: AlarmClearedPayload


class WearableLinkLostBody(EventBodyBase):
    type: Literal["wearable.link_lost"]
    payload: WearableLinkPayload


class WearableLinkRestoredBody(EventBodyBase):
    type: Literal["wearable.link_restored"]
    payload: WearableLinkPayload


class DeviceBootBody(EventBodyBase):
    type: Literal["device.boot"]
    payload: DeviceBootPayload


EventBody = Annotated[
    Union[
        FallSuspectedBody,
        FallCancelledBody,
        FallConfirmedBody,
        AlarmClearedBody,
        WearableLinkLostBody,
        WearableLinkRestoredBody,
        DeviceBootBody,
    ],
    Field(discriminator="type"),
]


class EventEnvelope(EnvelopeCommon):
    kind: Literal["event"]
    body: EventBody


class EventsBatch(BaseModel):
    model_config = FORBID
    items: list[EventEnvelope] = Field(min_length=1, max_length=100)


# ---------- 心跳（§1.5.1） ----------

class BridgeInfo(BaseModel):
    model_config = FORBID
    bridge_id: str
    outbox_pending: int = Field(ge=0)
    rssi_dbm: int = Field(ge=-120, le=0)


class StatusBody(BaseModel):
    model_config = FORBID
    uptime_ms: int = Field(ge=0)
    state: Literal["idle", "walk", "fall_pending", "fall_confirmed"]
    wearable_link: bool
    frames_ok: int = Field(ge=0)
    frames_bad: int = Field(ge=0)
    fpga_ok: bool
    oled_ok: bool
    sd_ok: bool
    sd_drop: int = Field(ge=0)
    csi_mode: Literal["stub", "real"]
    bridge: BridgeInfo | None = None


class StatusEnvelope(EnvelopeCommon):
    kind: Literal["status"]
    device_ts_ms: int = Field(ge=0)
    body: StatusBody


# ---------- 遥测（§1.5.2，10 Hz 保峰降采样） ----------

class TelemetryPoint(BaseModel):
    model_config = FORBID
    offset_ms: int = Field(ge=0)
    acc_g: list[float] = Field(min_length=3, max_length=3)
    acc_peak_g: float = Field(gt=0)
    gyro_peak_dps: float = Field(ge=0)
    csi_var: int = Field(ge=0)
    state: int = Field(ge=0, le=3)


class TelemetryBody(BaseModel):
    model_config = FORBID
    dt_ms: int = Field(ge=10, le=10000)
    points: list[TelemetryPoint] = Field(min_length=1, max_length=60)


class TelemetryEnvelope(EnvelopeCommon):
    kind: Literal["telemetry"]
    body: TelemetryBody


# ---------- 回放片段（§1.5.3，int16 原始 + scale） ----------

class ClipScale(BaseModel):
    model_config = FORBID
    acc_lsb_per_g: float = Field(gt=0)
    gyro_lsb_per_dps: float = Field(gt=0)


class ClipBody(BaseModel):
    model_config = FORBID
    event_id: str = Field(min_length=5, max_length=96)
    rate_hz: int = Field(ge=1, le=200)
    scale: ClipScale
    impact_index: int = Field(ge=0)
    confirm_index: int = Field(ge=0)
    columns: list[str]
    rows: list[list[float]] = Field(min_length=1)


class ClipEnvelope(EnvelopeCommon):
    kind: Literal["clip"]
    body: ClipBody


# ---------- Ingest 响应 ----------

class RejectedItem(BaseModel):
    event_id: str
    code: str
    reason: str


class EventsIngestResult(BaseModel):
    accepted: list[str]
    duplicates: list[str]
    rejected: list[RejectedItem]
    server_time: str
