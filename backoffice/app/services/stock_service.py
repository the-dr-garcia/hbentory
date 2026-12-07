"""Stock business rules.

Validation is layered:
  1. Service layer (this module): quantity is a positive integer, the branch
     exists, the SKU exists in the Product API (on add), removals never go
     below zero, and only active common users act on their own branch.
  2. Database: CHECK (quantity >= 0), UNIQUE (branch_id, product_sku) and
     foreign keys are the final safety net if anything bypasses this module.

Functions flush but never commit: the caller (route / script) owns the transaction.
"""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Branch, Stock, User, UserRole
from app.services.product_client import ProductClient

SKU_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9-]{0,63}$")


# ---------- errors ----------
class StockError(Exception):
    """Base class for every stock rule violation."""


class InvalidQuantity(StockError):
    pass


class InvalidSku(StockError):
    pass


class BranchNotFound(StockError):
    pass


class ProductNotFound(StockError):
    pass


class StockNotFound(StockError):
    pass


class InsufficientStock(StockError):
    def __init__(self, sku: str, available: int, requested: int):
        self.available = available
        self.requested = requested
        super().__init__(
            f"Cannot remove {requested} unit(s) of {sku}: only {available} available."
        )


class NotAllowed(StockError):
    pass


# ---------- input validation ----------
def parse_quantity(value: object) -> int:
    """Accept a positive integer (or a string of digits, as sent by HTML forms)."""
    if isinstance(value, bool):
        raise InvalidQuantity("Quantity must be a positive integer.")
    if isinstance(value, str):
        value = value.strip()
        if not value.isdigit():
            raise InvalidQuantity("Quantity must be a positive integer.")
        value = int(value)
    if not isinstance(value, int) or value <= 0:
        raise InvalidQuantity("Quantity must be a positive integer.")
    return value


def normalize_sku(sku: str) -> str:
    if not isinstance(sku, str):
        raise InvalidSku("Product SKU is required.")
    sku = sku.strip().upper()
    if not SKU_PATTERN.fullmatch(sku):
        raise InvalidSku(f"'{sku}' is not a valid product SKU.")
    return sku


def _require_branch(session: Session, branch_id: int) -> Branch:
    branch = session.get(Branch, branch_id)
    if branch is None:
        raise BranchNotFound(f"Branch {branch_id} does not exist.")
    return branch


def _get_row(session: Session, branch_id: int, sku: str, lock: bool = False) -> Stock | None:
    stmt = select(Stock).where(Stock.branch_id == branch_id, Stock.product_sku == sku)
    if lock:
        stmt = stmt.with_for_update()  # serialize concurrent changes on PostgreSQL
    return session.scalars(stmt).one_or_none()


# ---------- branch-level operations (used by routes and by the seed script) ----------
def add_stock_to_branch(
    session: Session, branch_id: int, sku: str, quantity: object, products: ProductClient
) -> Stock:
    qty = parse_quantity(quantity)
    sku = normalize_sku(sku)
    _require_branch(session, branch_id)
    # Fail closed: ProductServiceUnavailable propagates if the API is down.
    if not products.product_exists(sku):
        raise ProductNotFound(f"Product {sku} does not exist in the Product API.")

    row = _get_row(session, branch_id, sku, lock=True)
    if row is None:
        row = Stock(branch_id=branch_id, product_sku=sku, quantity=qty)
        session.add(row)
    else:
        row.quantity += qty
    session.flush()
    return row


def remove_stock_from_branch(
    session: Session, branch_id: int, sku: str, quantity: object
) -> Stock:
    qty = parse_quantity(quantity)
    sku = normalize_sku(sku)
    _require_branch(session, branch_id)
    # No Product API call needed: the row must already exist locally.
    row = _get_row(session, branch_id, sku, lock=True)
    if row is None:
        raise StockNotFound(f"There is no stock of {sku} in this branch.")
    if row.quantity < qty:
        raise InsufficientStock(sku, row.quantity, qty)
    row.quantity -= qty  # rows stay at 0 instead of being deleted
    session.flush()
    return row


def get_branch_quantity(session: Session, branch_id: int, sku: str) -> int:
    _require_branch(session, branch_id)
    row = _get_row(session, branch_id, normalize_sku(sku))
    return row.quantity if row else 0


def list_branch_stock(session: Session, branch_id: int, only_available: bool = True) -> list[Stock]:
    _require_branch(session, branch_id)
    stmt = select(Stock).where(Stock.branch_id == branch_id).order_by(Stock.product_sku)
    if only_available:
        stmt = stmt.where(Stock.quantity > 0)
    return list(session.scalars(stmt))


# ---------- user-level operations (authorization + own branch only) ----------
def branch_of(user: User) -> int:
    """The only branch a user may operate on. The branch never comes from user input."""
    if not user.is_active:
        raise NotAllowed("Deleted users cannot operate on stock.")
    if user.role != UserRole.COMMON or user.branch_id is None:
        raise NotAllowed("Only branch users can manage stock.")
    return user.branch_id


def add_stock(session: Session, user: User, sku: str, quantity: object, products: ProductClient) -> Stock:
    return add_stock_to_branch(session, branch_of(user), sku, quantity, products)


def remove_stock(session: Session, user: User, sku: str, quantity: object) -> Stock:
    return remove_stock_from_branch(session, branch_of(user), sku, quantity)


def consult_stock(session: Session, user: User, sku: str) -> int:
    return get_branch_quantity(session, branch_of(user), sku)


def list_my_stock(session: Session, user: User) -> list[Stock]:
    return list_branch_stock(session, branch_of(user))
