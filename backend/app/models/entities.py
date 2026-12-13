"""SQLAlchemy ORM 模型（全部 11 张表）。

设计要点：
- 业务主键为 ULID 字符串（inc_* / act_* / clip_* ...），自增 id 仅作内部索引；
- 时间字段：业务时刻保留原始 ISO 字符串（含 +08:00 偏移，保证口径一致），
  另存 ts (DateTime UTC) 便于排序与窗口查询；
- JSON 列在 SQLite 与 MySQL 上均可移植。
"""
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(tz=timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(16))  # caregiver / family / demo
    display_name: Mapped[str] = mapped_column(String(128), default="")
    bound_elder_ids: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Elder(Base):
    __tablename__ = "elders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    elder_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(128))
    age: Mapped[int] = mapped_column(Integer, nullable=True)
    living_mode: Mapped[str] = mapped_column(String(32), default="居家独居")
    health_profile: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    elder_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("elders.elder_id"), nullable=True, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    fw_version: Mapped[str] = mapped_column(String(64), default="")
    current_edge_state: Mapped[str] = mapped_column(String(16), default="idle")
    wearable_link: Mapped[bool] = mapped_column(Boolean, default=True)
    frames_ok: Mapped[int | None] = mapped_column(Integer, nullable=True, default=0)
    frames_bad: Mapped[int | None] = mapped_column(Integer, nullable=True, default=0)
    oled_ok: Mapped[bool] = mapped_column(Boolean, default=True)
    sd_ok: Mapped[bool] = mapped_column(Boolean, default=True)
    csi_mode: Mapped[str] = mapped_column(String(16), default="stub")
    last_boot_id: Mapped[int] = mapped_column(Integer, default=0)
    last_evt_seq: Mapped[int] = mapped_column(Integer, default=0)
    last_heartbeat_at: Mapped[str] = mapped_column(String(40), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class EdgeEvent(Base):
    __tablename__ = "edge_events"
    __table_args__ = (
        Index("ix_edge_events_order", "device_id", "boot_id", "evt_seq"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(96), unique=True, index=True)
    device_id: Mapped[str] = mapped_column(String(64), index=True)
    boot_id: Mapped[int] = mapped_column(Integer)
    evt_seq: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(32), index=True)
    source: Mapped[str] = mapped_column(String(16))
    device_ts_ms: Mapped[int] = mapped_column(BigInteger, default=0)
    occurred_at: Mapped[str] = mapped_column(String(40))
    ts: Mapped[datetime] = mapped_column(DateTime)  # occurred_at 解析后的 UTC，用于排序
    time_quality: Mapped[str] = mapped_column(String(16))
    bridge_observed_at: Mapped[str] = mapped_column(String(40), default="")
    received_at: Mapped[str] = mapped_column(String(40))
    replayed_after_outage: Mapped[bool] = mapped_column(Boolean, default=False)
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        Index("ix_incidents_elder_created", "elder_id", "created_at"),
        UniqueConstraint("event_id", name="uq_incidents_event_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    elder_id: Mapped[str] = mapped_column(String(64), index=True)
    device_id: Mapped[str] = mapped_column(String(64))
    event_id: Mapped[str] = mapped_column(String(96), index=True)  # 关联 fall.confirmed
    source: Mapped[str] = mapped_column(String(16), default="live")
    care_status: Mapped[str] = mapped_column(String(16), default="open", index=True)
    edge_status: Mapped[str] = mapped_column(String(32), default="alarming")
    peak_acc_g: Mapped[float] = mapped_column(Float, default=0.0)
    confirm_latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    impact_at: Mapped[str] = mapped_column(String(40), default="")
    confirmed_at: Mapped[str] = mapped_column(String(40), default="")
    has_clip: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class CareAction(Base):
    __tablename__ = "care_actions"
    __table_args__ = (
        UniqueConstraint("incident_id", "idempotency_key", name="uq_action_idem"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    action_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    incident_id: Mapped[str] = mapped_column(String(64), ForeignKey("incidents.incident_id"), index=True)
    action: Mapped[str] = mapped_column(String(24))
    actor_name: Mapped[str] = mapped_column(String(128), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Interpretation(Base):
    __tablename__ = "interpretations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[str] = mapped_column(String(64), ForeignKey("incidents.incident_id"), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending/ready/fallback/failed
    severity: Mapped[str] = mapped_column(String(16), default="medium")
    headline: Mapped[str] = mapped_column(String(256), default="")
    narrative: Mapped[str] = mapped_column(Text, default="")
    risk_factors: Mapped[list] = mapped_column(JSON, default=list)
    recommended_actions: Mapped[list] = mapped_column(JSON, default=list)
    caregiver_brief: Mapped[str] = mapped_column(Text, default="")
    family_notice: Mapped[str] = mapped_column(Text, default="")
    model_meta: Mapped[dict] = mapped_column(JSON, default=dict)
    motion_semantics: Mapped[dict] = mapped_column(JSON, default=dict)
    knowledge_citations: Mapped[list] = mapped_column(JSON, default=list)
    reasoning_steps: Mapped[list] = mapped_column(JSON, default=list)
    prompt_version: Mapped[str] = mapped_column(String(16), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Clip(Base):
    __tablename__ = "clips"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    clip_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    event_id: Mapped[str] = mapped_column(String(96), index=True)
    incident_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("incidents.incident_id"), nullable=True, index=True)
    device_id: Mapped[str] = mapped_column(String(64), index=True)
    rate_hz: Mapped[int] = mapped_column(Integer, default=50)
    scale: Mapped[dict] = mapped_column(JSON)
    impact_index: Mapped[int] = mapped_column(Integer, default=0)
    confirm_index: Mapped[int] = mapped_column(Integer, default=0)
    columns: Mapped[list] = mapped_column(JSON)
    rows: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class TelemetryPoint(Base):
    __tablename__ = "telemetry_points"
    __table_args__ = (
        Index("ix_telemetry_device_ts", "device_id", "ts"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(String(64), index=True)
    ts: Mapped[datetime] = mapped_column(DateTime)  # UTC
    ts_iso: Mapped[str] = mapped_column(String(40))
    acc_g: Mapped[list] = mapped_column(JSON)
    acc_peak_g: Mapped[float] = mapped_column(Float)
    gyro_peak_dps: Mapped[float] = mapped_column(Float)
    csi_var: Mapped[int] = mapped_column(Integer, default=0)
    state: Mapped[int] = mapped_column(Integer, default=0)


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    notification_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    incident_id: Mapped[str] = mapped_column(String(64), index=True)
    headline: Mapped[str] = mapped_column(String(256), default="")
    family_notice: Mapped[str] = mapped_column(Text, default="")
    read_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Report(Base):
    """AI 健康周报：按老人与周期去重保存生成结果。"""

    __tablename__ = "reports"
    __table_args__ = (
        UniqueConstraint("elder_id", "period_key", name="uq_reports_elder_period"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    elder_id: Mapped[str] = mapped_column(String(64), index=True)
    period_key: Mapped[str] = mapped_column(String(32), default="")
    period_start: Mapped[str] = mapped_column(String(40))
    period_end: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(16), default="pending")
    content: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ProactiveAlert(Base):
    """10 Hz 日常遥测跌倒前兆预警记录。"""

    __tablename__ = "proactive_alerts"
    __table_args__ = (
        Index("ix_proactive_elder_created", "elder_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    elder_id: Mapped[str] = mapped_column(String(64), index=True)
    risk_score: Mapped[int] = mapped_column(Integer, default=0)
    risk_level: Mapped[str] = mapped_column(String(16), default="low")
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)  # active/acknowledged/dismissed
    window_mode: Mapped[str] = mapped_column(String(24), default="rolling_7d")
    signals: Mapped[list] = mapped_column(JSON, default=list)
    summary: Mapped[str] = mapped_column(Text, default="")
    recommendations: Mapped[list] = mapped_column(JSON, default=list)
    family_tip: Mapped[str] = mapped_column(Text, default="")
    knowledge_citations: Mapped[list] = mapped_column(JSON, default=list)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    model_meta: Mapped[dict] = mapped_column(JSON, default=dict)
    ack_by: Mapped[str] = mapped_column(String(128), default="")
    ack_note: Mapped[str] = mapped_column(Text, default="")
    ack_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class CopilotMessage(Base):
    """AI 照护副驾驶多轮对话记录（按老人与会话上下文隔离）。"""

    __tablename__ = "copilot_messages"
    __table_args__ = (
        Index("ix_copilot_elder_session", "elder_id", "session_key", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    message_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    elder_id: Mapped[str] = mapped_column(String(64), index=True)
    incident_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    session_key: Mapped[str] = mapped_column(String(128), index=True)
    user_id: Mapped[str] = mapped_column(String(64))
    user_role: Mapped[str] = mapped_column(String(16))
    role: Mapped[str] = mapped_column(String(16))  # user / assistant
    content: Mapped[str] = mapped_column(Text, default="")
    evidence_points: Mapped[list] = mapped_column(JSON, default=list)
    knowledge_citations: Mapped[list] = mapped_column(JSON, default=list)
    suggested_followups: Mapped[list] = mapped_column(JSON, default=list)
    model_meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
