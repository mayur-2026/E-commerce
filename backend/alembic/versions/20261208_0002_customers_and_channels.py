"""Add customers table and multi-channel support (web vs zivva)

Revision ID: 20261208_0002
Revises: 20261208_0001
Create Date: 2026-12-08

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261208_0002"
down_revision: Union[str, None] = "20261208_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("default_shipping_address", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_customers_email", "customers", ["email"], unique=True)

    with op.batch_alter_table("carts") as batch_op:
        batch_op.add_column(
            sa.Column("channel", sa.String(length=16), nullable=False, server_default="zivva")
        )
        batch_op.add_column(sa.Column("customer_id", sa.String(length=36), nullable=True))
        batch_op.alter_column("agent_key_id", existing_type=sa.String(length=36), nullable=True)
        batch_op.create_index("ix_carts_channel", ["channel"], unique=False)
        batch_op.create_index("ix_carts_customer_id", ["customer_id"], unique=False)
        batch_op.create_foreign_key(
            "fk_carts_customer_id",
            "customers",
            ["customer_id"],
            ["id"],
            ondelete="CASCADE",
        )

    with op.batch_alter_table("orders") as batch_op:
        batch_op.add_column(
            sa.Column("channel", sa.String(length=16), nullable=False, server_default="zivva")
        )
        batch_op.add_column(sa.Column("customer_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("external_reference", sa.String(length=120), nullable=True))
        batch_op.alter_column("agent_key_id", existing_type=sa.String(length=36), nullable=True)
        batch_op.create_index("ix_orders_channel", ["channel"], unique=False)
        batch_op.create_index("ix_orders_customer_id", ["customer_id"], unique=False)
        batch_op.create_foreign_key(
            "fk_orders_customer_id",
            "customers",
            ["customer_id"],
            ["id"],
            ondelete="RESTRICT",
        )

    with op.batch_alter_table("idempotency_records") as batch_op:
        batch_op.add_column(
            sa.Column("actor_key", sa.String(length=80), nullable=False, server_default="")
        )
        batch_op.add_column(sa.Column("customer_id", sa.String(length=36), nullable=True))
        batch_op.alter_column("agent_key_id", existing_type=sa.String(length=36), nullable=True)
        batch_op.drop_constraint("uq_idempotency_agent_endpoint_key", type_="unique")
        batch_op.create_unique_constraint(
            "uq_idempotency_actor_endpoint_key",
            ["actor_key", "endpoint", "idempotency_key"],
        )
        batch_op.create_foreign_key(
            "fk_idempotency_customer_id",
            "customers",
            ["customer_id"],
            ["id"],
            ondelete="CASCADE",
        )

    with op.batch_alter_table("audit_logs") as batch_op:
        batch_op.add_column(sa.Column("customer_id", sa.String(length=36), nullable=True))
        batch_op.create_index("ix_audit_logs_customer_id", ["customer_id"], unique=False)
        batch_op.create_foreign_key(
            "fk_audit_logs_customer_id",
            "customers",
            ["customer_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("audit_logs") as batch_op:
        batch_op.drop_constraint("fk_audit_logs_customer_id", type_="foreignkey")
        batch_op.drop_index("ix_audit_logs_customer_id")
        batch_op.drop_column("customer_id")

    with op.batch_alter_table("idempotency_records") as batch_op:
        batch_op.drop_constraint("fk_idempotency_customer_id", type_="foreignkey")
        batch_op.drop_constraint("uq_idempotency_actor_endpoint_key", type_="unique")
        batch_op.create_unique_constraint(
            "uq_idempotency_agent_endpoint_key",
            ["agent_key_id", "endpoint", "idempotency_key"],
        )
        batch_op.alter_column("agent_key_id", existing_type=sa.String(length=36), nullable=False)
        batch_op.drop_column("customer_id")
        batch_op.drop_column("actor_key")

    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_constraint("fk_orders_customer_id", type_="foreignkey")
        batch_op.drop_index("ix_orders_customer_id")
        batch_op.drop_index("ix_orders_channel")
        batch_op.alter_column("agent_key_id", existing_type=sa.String(length=36), nullable=False)
        batch_op.drop_column("external_reference")
        batch_op.drop_column("customer_id")
        batch_op.drop_column("channel")

    with op.batch_alter_table("carts") as batch_op:
        batch_op.drop_constraint("fk_carts_customer_id", type_="foreignkey")
        batch_op.drop_index("ix_carts_customer_id")
        batch_op.drop_index("ix_carts_channel")
        batch_op.alter_column("agent_key_id", existing_type=sa.String(length=36), nullable=False)
        batch_op.drop_column("customer_id")
        batch_op.drop_column("channel")

    op.drop_index("ix_customers_email", table_name="customers")
    op.drop_table("customers")
