"""add unique incident event id

Revision ID: 5f7a8b9c01d02
Revises: 5f6a7b8c9d01
Create Date: 2026-12-06
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "5f7a8b9c01d02"
down_revision: Union[str, Sequence[str], None] = "5f6a7b8c9d01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("incidents") as batch_op:
        batch_op.drop_index(batch_op.f("ix_incidents_event_id"))
        batch_op.create_unique_constraint("uq_incidents_event_id", ["event_id"])


def downgrade() -> None:
    with op.batch_alter_table("incidents") as batch_op:
        batch_op.drop_constraint("uq_incidents_event_id", type_="unique")
        batch_op.create_index(batch_op.f("ix_incidents_event_id"), ["event_id"], unique=False)
