"""add ai deepening tables and columns

Revision ID: a1b2c3d4e507
Revises: 9b2c3d4e5f06
Create Date: 2026-12-13
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1b2c3d4e507"
down_revision: Union[str, Sequence[str], None] = "9b2c3d4e5f06"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("elders") as batch_op:
        batch_op.add_column(sa.Column("health_profile", sa.JSON(), nullable=True))

    with op.batch_alter_table("interpretations") as batch_op:
        batch_op.add_column(sa.Column("motion_semantics", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("knowledge_citations", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("reasoning_steps", sa.JSON(), nullable=True))

    op.create_table(
        "proactive_alerts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("alert_id", sa.String(length=64), nullable=False),
        sa.Column("elder_id", sa.String(length=64), nullable=False),
        sa.Column("risk_score", sa.Integer(), nullable=False),
        sa.Column("risk_level", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("window_mode", sa.String(length=24), nullable=False),
        sa.Column("signals", sa.JSON(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("recommendations", sa.JSON(), nullable=False),
        sa.Column("family_tip", sa.Text(), nullable=False),
        sa.Column("knowledge_citations", sa.JSON(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("model_meta", sa.JSON(), nullable=False),
        sa.Column("ack_by", sa.String(length=128), nullable=False),
        sa.Column("ack_note", sa.Text(), nullable=False),
        sa.Column("ack_at", sa.String(length=40), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("alert_id"),
    )
    op.create_index("ix_proactive_alerts_alert_id", "proactive_alerts", ["alert_id"], unique=True)
    op.create_index("ix_proactive_alerts_elder_id", "proactive_alerts", ["elder_id"], unique=False)
    op.create_index("ix_proactive_alerts_status", "proactive_alerts", ["status"], unique=False)
    op.create_index("ix_proactive_elder_created", "proactive_alerts", ["elder_id", "created_at"], unique=False)

    op.create_table(
        "copilot_messages",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("message_id", sa.String(length=64), nullable=False),
        sa.Column("elder_id", sa.String(length=64), nullable=False),
        sa.Column("incident_id", sa.String(length=64), nullable=True),
        sa.Column("session_key", sa.String(length=128), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("user_role", sa.String(length=16), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("evidence_points", sa.JSON(), nullable=False),
        sa.Column("knowledge_citations", sa.JSON(), nullable=False),
        sa.Column("suggested_followups", sa.JSON(), nullable=False),
        sa.Column("model_meta", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("message_id"),
    )
    op.create_index("ix_copilot_messages_message_id", "copilot_messages", ["message_id"], unique=True)
    op.create_index("ix_copilot_messages_elder_id", "copilot_messages", ["elder_id"], unique=False)
    op.create_index("ix_copilot_messages_incident_id", "copilot_messages", ["incident_id"], unique=False)
    op.create_index("ix_copilot_messages_session_key", "copilot_messages", ["session_key"], unique=False)
    op.create_index("ix_copilot_elder_session", "copilot_messages", ["elder_id", "session_key", "created_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_copilot_elder_session", table_name="copilot_messages")
    op.drop_index("ix_copilot_messages_session_key", table_name="copilot_messages")
    op.drop_index("ix_copilot_messages_incident_id", table_name="copilot_messages")
    op.drop_index("ix_copilot_messages_elder_id", table_name="copilot_messages")
    op.drop_index("ix_copilot_messages_message_id", table_name="copilot_messages")
    op.drop_table("copilot_messages")

    op.drop_index("ix_proactive_elder_created", table_name="proactive_alerts")
    op.drop_index("ix_proactive_alerts_status", table_name="proactive_alerts")
    op.drop_index("ix_proactive_alerts_elder_id", table_name="proactive_alerts")
    op.drop_index("ix_proactive_alerts_alert_id", table_name="proactive_alerts")
    op.drop_table("proactive_alerts")

    with op.batch_alter_table("interpretations") as batch_op:
        batch_op.drop_column("reasoning_steps")
        batch_op.drop_column("knowledge_citations")
        batch_op.drop_column("motion_semantics")

    with op.batch_alter_table("elders") as batch_op:
        batch_op.drop_column("health_profile")
