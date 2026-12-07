"""Model constraints + stock rules, on an in-memory SQLite database."""
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import Base
from app.models import Branch, Stock, User, UserRole
from app.security import hash_password, verify_password
from app.services import stock_service as svc
from app.services.product_client import ProductServiceUnavailable


class FakeProducts:
    def __init__(self, known=("HB-LAP-1001", "HB-KBD-4101"), down=False):
        self.known, self.down = set(known), down

    def product_exists(self, sku):
        if self.down:
            raise ProductServiceUnavailable("down")
        return sku in self.known


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    event.listen(engine, "connect", lambda c, _: c.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


@pytest.fixture
def data(session):
    a, b = Branch(code="A", name="Branch A"), Branch(code="B", name="Branch B")
    session.add_all([a, b])
    session.flush()
    admin = User(username="admin", password_hash=hash_password("x"), role=UserRole.ADMIN)
    clerk = User(username="clerk", password_hash=hash_password("pw"), role=UserRole.COMMON, branch_id=a.id)
    session.add_all([admin, clerk])
    session.flush()
    return {"a": a, "b": b, "admin": admin, "clerk": clerk}


# ---------- schema rules ----------
def test_common_user_requires_branch(session):
    session.add(User(username="u", password_hash="h", role=UserRole.COMMON))
    with pytest.raises(IntegrityError):
        session.flush()


def test_admin_cannot_have_branch(session, data):
    data["admin"].branch_id = data["a"].id
    with pytest.raises(IntegrityError):
        session.flush()


def test_only_one_admin(session, data):
    session.add(User(username="admin2", password_hash="h", role=UserRole.ADMIN))
    with pytest.raises(IntegrityError):
        session.flush()


def test_db_rejects_negative_quantity(session, data):
    session.add(Stock(branch_id=data["a"].id, product_sku="HB-LAP-1001", quantity=-1))
    with pytest.raises(IntegrityError):
        session.flush()


def test_one_row_per_branch_and_sku(session, data):
    session.add_all([
        Stock(branch_id=data["a"].id, product_sku="HB-LAP-1001", quantity=1),
        Stock(branch_id=data["a"].id, product_sku="HB-LAP-1001", quantity=2),
    ])
    with pytest.raises(IntegrityError):
        session.flush()


def test_password_is_hashed():
    h = hash_password("secret")
    assert h.startswith("$argon2id$") and "secret" not in h
    assert verify_password("secret", h) and not verify_password("nope", h)


# ---------- service rules ----------
def test_add_then_add_accumulates(session, data):
    p = FakeProducts()
    svc.add_stock(session, data["clerk"], "hb-lap-1001", 3, p)
    row = svc.add_stock(session, data["clerk"], "HB-LAP-1001", "2", p)
    assert row.quantity == 5 and row.branch_id == data["a"].id


@pytest.mark.parametrize("qty", [0, -3, 1.5, "abc", "", True, None, "-2"])
def test_quantity_must_be_positive_integer(session, data, qty):
    with pytest.raises(svc.InvalidQuantity):
        svc.add_stock(session, data["clerk"], "HB-LAP-1001", qty, FakeProducts())


def test_unknown_product_rejected(session, data):
    with pytest.raises(svc.ProductNotFound):
        svc.add_stock(session, data["clerk"], "HB-NOPE-0000", 1, FakeProducts())


def test_product_api_down_fails_closed(session, data):
    with pytest.raises(ProductServiceUnavailable):
        svc.add_stock(session, data["clerk"], "HB-LAP-1001", 1, FakeProducts(down=True))


def test_cannot_remove_more_than_available(session, data):
    svc.add_stock(session, data["clerk"], "HB-LAP-1001", 2, FakeProducts())
    with pytest.raises(svc.InsufficientStock):
        svc.remove_stock(session, data["clerk"], "HB-LAP-1001", 3)
    assert svc.consult_stock(session, data["clerk"], "HB-LAP-1001") == 2


def test_remove_to_zero_hides_from_listing(session, data):
    svc.add_stock(session, data["clerk"], "HB-LAP-1001", 2, FakeProducts())
    svc.remove_stock(session, data["clerk"], "HB-LAP-1001", 2)
    assert svc.consult_stock(session, data["clerk"], "HB-LAP-1001") == 0
    assert svc.list_my_stock(session, data["clerk"]) == []


def test_remove_missing_row(session, data):
    with pytest.raises(svc.StockNotFound):
        svc.remove_stock(session, data["clerk"], "HB-KBD-4101", 1)


def test_unknown_branch_rejected(session, data):
    with pytest.raises(svc.BranchNotFound):
        svc.add_stock_to_branch(session, 999, "HB-LAP-1001", 1, FakeProducts())


def test_admin_cannot_manage_stock(session, data):
    with pytest.raises(svc.NotAllowed):
        svc.add_stock(session, data["admin"], "HB-LAP-1001", 1, FakeProducts())


def test_deleted_user_cannot_manage_stock(session, data):
    data["clerk"].deleted_at = datetime.now(timezone.utc)
    with pytest.raises(svc.NotAllowed):
        svc.list_my_stock(session, data["clerk"])


def test_user_only_sees_own_branch(session, data):
    svc.add_stock_to_branch(session, data["b"].id, "HB-KBD-4101", 4, FakeProducts())
    assert svc.list_my_stock(session, data["clerk"]) == []
