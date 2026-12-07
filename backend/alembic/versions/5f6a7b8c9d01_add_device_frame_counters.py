"""add device frame counters

Revision ID: 5f6a7b8c9d01
Revises: b79912688aeb
Create Date: 2026-12-06
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "5f6a7b8c9d01"
down_revision: Union[str, Sequence[str], None] = "b79912688aeb"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("devices") as batch_op:
        batch_op.add_column(sa.Column("frames_ok", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("frames_bad", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("devices") as batch_op:
        batch_op.drop_column("frames_bad")
        batch_op.drop_column("frames_ok")
