"""Add customer refund request fields on orders

Revision ID: 20261210_0004
Revises: 20261208_0003
Create Date: 2026-12-10

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261210_0004"
down_revision: Union[str, None] = "20261208_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column("refund_status", sa.String(length=32), nullable=False, server_default="none"),
    )
    op.add_column("orders", sa.Column("refund_reason", sa.Text(), nullable=True))
    op.create_index("ix_orders_refund_status", "orders", ["refund_status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_orders_refund_status", table_name="orders")
    op.drop_column("orders", "refund_reason")
    op.drop_column("orders", "refund_status")
