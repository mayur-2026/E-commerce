"""Add guest_email column on orders for guest checkout URLs

Revision ID: 20261217_0005
Revises: 20261210_0004
Create Date: 2026-12-17

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261217_0005"
down_revision: Union[str, None] = "20261210_0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("guest_email", sa.String(length=255), nullable=True))
    op.create_index("ix_orders_guest_email", "orders", ["guest_email"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_orders_guest_email", table_name="orders")
    op.drop_column("orders", "guest_email")
