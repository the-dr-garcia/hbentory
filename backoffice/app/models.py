"""SQLAlchemy models for the Backoffice database.

Only local data lives here: branches, users and stock quantities.
Product details (name, price, description, ...) are NEVER stored; a stock
row only keeps the product SKU used by the external Product API.
"""
from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class UserRole(str, enum.Enum):
    ADMIN = "admin"
    COMMON = "common"


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class Branch(TimestampMixin, Base):
    __tablename__ = "branches"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    address: Mapped[str | None] = mapped_column(String(255))

    users: Mapped[list[User]] = relationship(back_populates="branch")
    stock_items: Mapped[list[Stock]] = relationship(back_populates="branch")

    def __repr__(self) -> str:
        return f"<Branch {self.code}>"


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        # A common user belongs to exactly one branch; the admin to none
        # (so the admin can never be tied to stock management).
        CheckConstraint(
            "(role = 'admin' AND branch_id IS NULL) OR "
            "(role = 'common' AND branch_id IS NOT NULL)",
            name="role_branch",
        ),
        # Only one admin user can ever exist.
        Index(
            "uq_users_single_admin",
            "role",
            unique=True,
            postgresql_where=text("role = 'admin'"),
            sqlite_where=text("role = 'admin'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(
            UserRole,
            name="user_role",
            native_enum=False,
            create_constraint=True,
            length=10,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=UserRole.COMMON,
    )
    branch_id: Mapped[int | None] = mapped_column(
        ForeignKey("branches.id", ondelete="RESTRICT")
    )
    # Soft delete: NULL = active, a timestamp = deleted. Rows are never removed.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    branch: Mapped[Branch | None] = relationship(back_populates="users")

    @property
    def is_active(self) -> bool:
        return self.deleted_at is None

    @property
    def is_admin(self) -> bool:
        return self.role == UserRole.ADMIN

    def __repr__(self) -> str:
        return f"<User {self.username} ({self.role.value})>"


class Stock(TimestampMixin, Base):
    __tablename__ = "stock"
    __table_args__ = (
        UniqueConstraint("branch_id", "product_sku", name="uq_stock_branch_sku"),
        CheckConstraint("quantity >= 0", name="quantity_non_negative"),
        Index("ix_stock_product_sku", "product_sku"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(
        ForeignKey("branches.id", ondelete="RESTRICT"), nullable=False
    )
    # External identifier only (e.g. "HB-LAP-1001"); details come from the Product API.
    product_sku: Mapped[str] = mapped_column(String(64), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    branch: Mapped[Branch] = relationship(back_populates="stock_items")

    def __repr__(self) -> str:
        return f"<Stock {self.product_sku} @branch={self.branch_id} qty={self.quantity}>"
