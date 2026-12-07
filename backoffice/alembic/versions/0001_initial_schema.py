"""Initial schema: branches, users, stock.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-07
"""
from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "branches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("address", sa.String(255), nullable=True),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_branches"),
        sa.UniqueConstraint("code", name="uq_branches_code"),
    )

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(50), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(10), nullable=False),
        sa.Column("branch_id", sa.Integer(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("username", name="uq_users_username"),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branches.id"], name="fk_users_branch_id_branches", ondelete="RESTRICT"
        ),
        sa.CheckConstraint("role IN ('admin', 'common')", name="user_role"),
        sa.CheckConstraint(
            "(role = 'admin' AND branch_id IS NULL) OR (role = 'common' AND branch_id IS NOT NULL)",
            name="role_branch",
        ),
    )
    op.create_index(
        "uq_users_single_admin",
        "users",
        ["role"],
        unique=True,
        postgresql_where=sa.text("role = 'admin'"),
        sqlite_where=sa.text("role = 'admin'"),
    )

    op.create_table(
        "stock",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("branch_id", sa.Integer(), nullable=False),
        sa.Column("product_sku", sa.String(64), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_stock"),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branches.id"], name="fk_stock_branch_id_branches", ondelete="RESTRICT"
        ),
        sa.UniqueConstraint("branch_id", "product_sku", name="uq_stock_branch_sku"),
        sa.CheckConstraint("quantity >= 0", name="quantity_non_negative"),
    )
    op.create_index("ix_stock_product_sku", "stock", ["product_sku"])


def downgrade() -> None:
    op.drop_index("ix_stock_product_sku", table_name="stock")
    op.drop_table("stock")
    op.drop_index("uq_users_single_admin", table_name="users")
    op.drop_table("users")
    op.drop_table("branches")
