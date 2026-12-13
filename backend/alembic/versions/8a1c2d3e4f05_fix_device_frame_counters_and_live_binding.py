"""fix device frame counters and live device binding

Revision ID: 8a1c2d3e4f05
Revises: 5f7a8b9c01d02
Create Date: 2026-12-08
"""
from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa
from sqlalchemy import text

from app.core.config import get_settings


revision: str = "8a1c2d3e4f05"
down_revision: Union[str, Sequence[str], None] = ("5f7a8b9c01d02", "c31d0f7a4d5a")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(text("UPDATE devices SET frames_ok = 0 WHERE frames_ok IS NULL"))
    bind.execute(text("UPDATE devices SET frames_bad = 0 WHERE frames_bad IS NULL"))
    with op.batch_alter_table("devices") as batch_op:
        batch_op.alter_column(
            "frames_ok",
            existing_type=sa.Integer(),
            nullable=True,
            server_default="0",
        )
        batch_op.alter_column(
            "frames_bad",
            existing_type=sa.Integer(),
            nullable=True,
            server_default="0",
        )

    settings = get_settings()
    live_device_id = settings.live_device_id
    if not live_device_id:
        return

    exists = (
        None
        if context.is_offline_mode()
        else bind.execute(
            text("SELECT 1 FROM elders WHERE elder_id = :elder_id"),
            {"elder_id": "eld_live_01"},
        ).first()
    )
    if exists is None:
        bind.execute(
            text(
                "INSERT INTO elders (elder_id, display_name, age, living_mode, created_at) "
                "VALUES (:elder_id, :display_name, :age, :living_mode, CURRENT_TIMESTAMP)"
            ),
            {
                "elder_id": "eld_live_01",
                "display_name": "真机联调档案",
                "age": 78,
                "living_mode": "居家独居",
            },
        )
    bind.execute(
        text(
            "UPDATE devices SET elder_id = :elder_id "
            "WHERE device_id = :device_id"
        ),
        {"elder_id": "eld_live_01", "device_id": live_device_id},
    )


def downgrade() -> None:
    bind = op.get_bind()
    settings = get_settings()
    if settings.live_device_id:
        bind.execute(
            text(
                "UPDATE devices SET elder_id = :elder_id "
                "WHERE device_id = :device_id"
            ),
            {"elder_id": "eld_demo_01", "device_id": settings.live_device_id},
        )
    with op.batch_alter_table("devices") as batch_op:
        batch_op.alter_column(
            "frames_ok",
            existing_type=sa.Integer(),
            nullable=True,
            server_default=None,
        )
        batch_op.alter_column(
            "frames_bad",
            existing_type=sa.Integer(),
            nullable=True,
            server_default=None,
        )
