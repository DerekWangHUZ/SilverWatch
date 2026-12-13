"""云端后端 ↔ 前端 REST 契约模型（§2.2–§2.3）。"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FORBID = ConfigDict(extra="forbid")


# ---------- 认证（§2.3.1） ----------

class LoginRequest(BaseModel):
    model_config = FORBID
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    user_id: str
    role: str
    display_name: str
    bound_elder_ids: list[str] = []


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class WsTicketResponse(BaseModel):
    """WS 连接一次性票据：浏览器握手以 ?ticket= 携带，用后即焚。"""
    ticket: str
    expires_in: int


# ---------- 老人与设备（§2.3.2） ----------

class ElderHealthProfile(BaseModel):
    model_config = FORBID
    chronic_conditions: list[str] = Field(default_factory=list, max_length=12)
    mobility_aid: str = Field(default="无", max_length=32)
    fall_history_90d: int = Field(default=0, ge=0, le=50)
    home_hazards: list[str] = Field(default_factory=list, max_length=12)
    care_notes: str = Field(default="", max_length=500)
    emergency_contact_hint: str = Field(default="", max_length=120)


class ElderCard(BaseModel):
    elder_id: str
    display_name: str
    age: int | None = None
    living_mode: str
    device_id: str | None = None
    device_online: bool = False
    wearable_link: bool = True
    current_edge_state: str = "idle"
    last_acc_peak_g: float | None = None
    active_incident_id: str | None = None
    last_seen_at: str | None = None
    health_profile: ElderHealthProfile = Field(default_factory=ElderHealthProfile)


class ElderListResponse(BaseModel):
    items: list[ElderCard]
    next_cursor: str | None = None


class DeviceOut(BaseModel):
    device_id: str
    elder_id: str | None = None
    online: bool = False
    wearable_link: bool = True
    oled_ok: bool = True
    sd_ok: bool = True
    csi_mode: str = "stub"
    fw_version: str = ""
    current_edge_state: str = "idle"
    frames_ok: int | None = None
    frames_bad: int | None = None


class DeviceDetailOut(DeviceOut):
    last_boot_id: int = 0
    last_evt_seq: int = 0
    last_heartbeat_at: str | None = None


class DeviceListResponse(BaseModel):
    items: list[DeviceOut]
    next_cursor: str | None = None


# ---------- 工单（§2.3.3） ----------

class InterpretationSummary(BaseModel):
    status: str
    severity: str
    headline: str
    is_fallback: bool = False


class IncidentOut(BaseModel):
    incident_id: str
    elder_id: str
    device_id: str
    event_id: str
    source: str
    care_status: str
    edge_status: str
    peak_acc_g: float
    confirm_latency_ms: int
    impact_at: str
    confirmed_at: str
    has_clip: bool
    created_at: str
    updated_at: str
    interpretation: InterpretationSummary | None = None


class IncidentListResponse(BaseModel):
    items: list[IncidentOut]
    next_cursor: str | None = None


class ActionRequest(BaseModel):
    model_config = FORBID
    action: Literal["ack", "dispatch", "resolve", "mark_false_alarm"]
    note: str = Field(default="", max_length=2000)


class ActionRecordOut(BaseModel):
    action_id: str
    action: str
    actor_name: str
    note: str
    created_at: str


class ActionResponse(BaseModel):
    incident_id: str
    care_status: str
    edge_status: str
    action_record: ActionRecordOut


class TimelineEntry(BaseModel):
    ts: str
    actor_type: Literal["edge", "cloud", "ai", "human"]
    event: str
    summary: str


class TimelineMetrics(BaseModel):
    edge_confirm_latency_ms: float | None = None
    edge_to_cloud_ingest_ms: float | None = None
    ingest_to_ai_ready_ms: float | None = None
    confirm_to_family_notified_ms: float | None = None


class TimelineResponse(BaseModel):
    incident_id: str
    metrics: TimelineMetrics
    entries: list[TimelineEntry]


# ---------- AI 解读（§2.2.3 / §2.3.4） ----------

class MotionPhase(BaseModel):
    phase_id: str
    label: str
    start_ms: float
    end_ms: float
    anchor_ms: float
    summary: str


class MotionSemanticsOut(BaseModel):
    available: bool = False
    rate_hz: int = 50
    sample_count: int = 0
    pre_activity: str = "unknown"
    pre_walk_ratio: float = 0.0
    pre_avg_gyro_dps: float = 0.0
    primary_peak_g: float = 0.0
    peak_gyro_dps: float = 0.0
    impulse_duration_ms: float = 0.0
    secondary_impact_detected: bool = False
    secondary_impact_g: float | None = None
    secondary_impact_ms: float | None = None
    posture_change_deg: float | None = None
    posture_shift_label: str = "unknown"
    confirm_twitch_count: int = 0
    struggle_attempt_count: int = 0
    post_confirm_recovery: bool = False
    final_posture_delta_deg: float | None = None
    phases: list[MotionPhase] = Field(default_factory=list)


class KnowledgeCitation(BaseModel):
    kb_id: str
    title: str
    category: str
    source: str


class KnowledgeCardOut(KnowledgeCitation):
    tags: list[str] = Field(default_factory=list)
    summary: str


class RecommendedAction(BaseModel):
    priority: int
    action: str
    detail: str


class InterpretationOut(BaseModel):
    status: str
    severity: str
    headline: str
    narrative: str
    risk_factors: list[str] = []
    recommended_actions: list[RecommendedAction] = []
    caregiver_brief: str
    family_notice: str
    model_meta: dict = {}
    motion_semantics: MotionSemanticsOut | None = None
    knowledge_citations: list[KnowledgeCitation] = []
    reasoning_steps: list[str] = []


class RegenerateResponse(BaseModel):
    incident_id: str
    status: str = "regenerate_queued"


# ---------- 遥测与回放（§2.3.5） ----------

class TelemetryPointOut(BaseModel):
    ts: str
    acc_g: list[float]
    acc_peak_g: float
    gyro_peak_dps: float
    csi_var: int
    state: int


class TelemetryResponse(BaseModel):
    items: list[TelemetryPointOut]
    next_cursor: str | None = None


class ClipResponse(BaseModel):
    incident_id: str
    event_id: str
    rate_hz: int
    sample_count: int
    impact_index: int
    confirm_index: int
    t_rel_ms: list[float]
    acc_x_g: list[float]
    acc_y_g: list[float]
    acc_z_g: list[float]
    acc_mag_g: list[float]
    gyro_x_dps: list[float]
    gyro_y_dps: list[float]
    gyro_z_dps: list[float]
    state: list[int]


# ---------- 通知（§2.3.6） ----------

class NotificationOut(BaseModel):
    notification_id: str
    incident_id: str
    headline: str
    family_notice: str
    read_at: str | None = None
    created_at: str


class NotificationListResponse(BaseModel):
    items: list[NotificationOut]
    next_cursor: str | None = None


# ---------- 演示控制（§2.3.7） ----------

class DemoScenarioOut(BaseModel):
    scenario_id: str
    title: str
    duration_s: float
    description: str


class DemoScenarioListResponse(BaseModel):
    items: list[DemoScenarioOut]


class DemoRunRequest(BaseModel):
    model_config = FORBID
    scenario_id: str
    elder_id: str = "eld_demo_01"
    speed: float = Field(default=1.0, gt=0, le=20)
    simulate_outage: bool = False


class DemoRunOut(BaseModel):
    run_id: str
    status: str
    device_id: str
    outbox_pending: int = 0


# ---------- AI 健康周报 ----------

class WeeklyReportContent(BaseModel):
    summary: str
    risk_level: Literal["low", "medium", "high", "critical"]
    fall_count: int = Field(ge=0)
    near_miss_count: int = Field(ge=0)
    activity_trend: Literal["up", "down", "stable"]
    recommendations: list[str]
    family_summary: str
    model_meta: dict = {}
    precursor_findings: list[str] = []
    knowledge_citations: list[KnowledgeCitation] = []
    proactive_risk_score: int | None = None


class WeeklyReportOut(BaseModel):
    report_id: str
    elder_id: str
    period_key: str
    period_start: str
    period_end: str
    status: Literal["pending", "ready", "fallback"]
    content: WeeklyReportContent
    created_at: str


# ---------- 10 Hz 跌倒前兆预警 ----------

class ProactiveSignal(BaseModel):
    code: str
    label: str
    severity: Literal["low", "medium", "high"]
    baseline_value: str
    recent_value: str
    delta_label: str
    detail: str


class ProactiveAlertOut(BaseModel):
    alert_id: str
    elder_id: str
    risk_score: int = Field(ge=0, le=100)
    risk_level: Literal["low", "elevated", "high"]
    status: Literal["active", "acknowledged", "dismissed"]
    window_mode: str = "rolling_7d"
    signals: list[ProactiveSignal] = Field(default_factory=list)
    summary: str
    recommendations: list[str] = Field(default_factory=list)
    family_tip: str = ""
    knowledge_citations: list[KnowledgeCitation] = Field(default_factory=list)
    metrics: dict = Field(default_factory=dict)
    model_meta: dict = Field(default_factory=dict)
    ack_by: str = ""
    ack_note: str = ""
    ack_at: str | None = None
    created_at: str


class RiskAlertListResponse(BaseModel):
    items: list[ProactiveAlertOut]


class RiskAckRequest(BaseModel):
    model_config = FORBID
    action: Literal["acknowledge", "dismiss"] = "acknowledge"
    note: str = Field(default="", max_length=1000)


class PrecursorSeedResponse(BaseModel):
    elder_id: str
    device_id: str
    telemetry_points_added: int
    near_miss_events_added: int
    alert: ProactiveAlertOut


# ---------- AI 照护副驾驶（Care Copilot） ----------

class CopilotChatRequest(BaseModel):
    model_config = FORBID
    question: str = Field(min_length=1, max_length=500)
    incident_id: str | None = Field(default=None, max_length=64)


class CopilotChatResponse(BaseModel):
    message_id: str
    elder_id: str
    incident_id: str | None = None
    answer: str
    evidence_points: list[str] = Field(default_factory=list)
    knowledge_citations: list[KnowledgeCitation] = Field(default_factory=list)
    suggested_followups: list[str] = Field(default_factory=list)
    model_meta: dict = Field(default_factory=dict)
    created_at: str


class CopilotHistoryItem(BaseModel):
    message_id: str
    role: Literal["user", "assistant"]
    content: str
    evidence_points: list[str] = Field(default_factory=list)
    knowledge_citations: list[KnowledgeCitation] = Field(default_factory=list)
    suggested_followups: list[str] = Field(default_factory=list)
    model_meta: dict = Field(default_factory=dict)
    created_at: str


class CopilotHistoryResponse(BaseModel):
    elder_id: str
    incident_id: str | None = None
    items: list[CopilotHistoryItem]


class CopilotDraftRequest(BaseModel):
    model_config = FORBID
    draft_type: Literal["callback_script", "care_note", "shift_handover", "family_checklist"]
    incident_id: str | None = Field(default=None, max_length=64)


class CopilotDraftResponse(BaseModel):
    draft_type: str
    title: str
    content: str
    checklist: list[str] = Field(default_factory=list)
    knowledge_citations: list[KnowledgeCitation] = Field(default_factory=list)
    model_meta: dict = Field(default_factory=dict)
