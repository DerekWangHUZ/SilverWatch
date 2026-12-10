"""add report period key

Revision ID: 9b2c3d4e5f06
Revises: 8a1c2d3e4f05
Create Date: 2026-12-08
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9b2c3d4e5f06"
down_revision: Union[str, Sequence[str], None] = "8a1c2d3e4f05"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("reports") as batch_op:
        batch_op.add_column(sa.Column("period_key", sa.String(length=32), nullable=True))

    bind = op.get_bind()
    if bind.dialect.name == "mysql":
        bind.exec_driver_sql(
            "UPDATE reports SET period_key = CONCAT('legacy_', report_id) "
            "WHERE period_key IS NULL OR period_key = ''"
        )
    else:
        bind.exec_driver_sql(
            "UPDATE reports SET period_key = 'legacy_' || report_id "
            "WHERE period_key IS NULL OR period_key = ''"
        )

    with op.batch_alter_table("reports") as batch_op:
        batch_op.alter_column(
            "period_key",
            existing_type=sa.String(length=32),
            nullable=False,
            server_default="",
        )
        batch_op.create_unique_constraint(
            "uq_reports_elder_period", ["elder_id", "period_key"]
        )


def downgrade() -> None:
    with op.batch_alter_table("reports") as batch_op:
        batch_op.drop_constraint("uq_reports_elder_period", type_="unique")
        batch_op.drop_column("period_key")
