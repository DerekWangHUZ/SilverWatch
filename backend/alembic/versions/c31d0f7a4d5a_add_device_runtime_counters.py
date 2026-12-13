"""add device runtime counters

Revision ID: c31d0f7a4d5a
Revises: b79912688aeb
Create Date: 2026-12-06 20:00:00.000000
"""
from typing import Sequence, Union

from alembic import context, op
from sqlalchemy import inspect
import sqlalchemy as sa


revision: str = "c31d0f7a4d5a"
down_revision: Union[str, None] = "b79912688aeb"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    existing = (
        set()
        if context.is_offline_mode()
        else {column["name"] for column in inspect(bind).get_columns("devices")}
    )
    columns = {
        "frames_ok": sa.Column("frames_ok", sa.Integer(), nullable=False, server_default="0"),
        "frames_bad": sa.Column("frames_bad", sa.Integer(), nullable=False, server_default="0"),
        "last_heartbeat_device_ms": sa.Column(
            "last_heartbeat_device_ms", sa.BigInteger(), nullable=False, server_default="0"
        ),
    }
    with op.batch_alter_table("devices") as batch_op:
        for name, column in columns.items():
            if name not in existing:
                batch_op.add_column(column)


def downgrade() -> None:
    bind = op.get_bind()
    existing = (
        {"frames_ok", "frames_bad", "last_heartbeat_device_ms"}
        if context.is_offline_mode()
        else {column["name"] for column in inspect(bind).get_columns("devices")}
    )
    with op.batch_alter_table("devices") as batch_op:
        for name in ("last_heartbeat_device_ms", "frames_bad", "frames_ok"):
            if name in existing:
                batch_op.drop_column(name)
