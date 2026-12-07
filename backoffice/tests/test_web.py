"""Backoffice web app end to end: auth, authorization, user management and stock pages.

Runs the real routes on an in-memory SQLite DB with a fake Product API.
"""
import re
from datetime import datetime, timezone

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db import Base
from app.deps import get_db, get_products
from app.main import app
from app.models import Branch, Stock, User, UserRole
from app.security import hash_password, verify_password
from app.services import user_service
from app.services.product_client import ProductServiceUnavailable

CATALOG = [
    {"sku": "HB-LAP-1001", "name": "Holberton Student Laptop 14", "category": "Laptops",
     "brand": "Holberton", "supplier_name": "Holberton Tools Co.", "unit_price": 799.0,
     "currency": "USD", "discontinued": False},
    {"sku": "HB-KBD-4101", "name": "Ergo Keyboard", "category": "Accessories",
     "brand": "Holberton", "supplier_name": "Holberton Tools Co.", "unit_price": 59.5,
     "currency": "USD", "discontinued": False},
    {"sku": "HB-OLD-1301", "name": "Legacy Dongle", "category": "Accessories",
     "brand": "Campus", "supplier_name": "Campus Supply", "unit_price": 5.0,
     "currency": "USD", "discontinued": True},
]


class FakeProducts:
    """Mimics the Product API's filtering, so the routes are tested against its real contract."""

    down = False

    def _check(self):
        if self.down:
            raise ProductServiceUnavailable("down")

    def get_catalog(self):
        self._check()
        return CATALOG

    def product_exists(self, sku):
        return any(p["sku"] == sku for p in self.get_catalog())

    def search_products(self, q="", category="", include_discontinued=False, limit=20, offset=0):
        self._check()
        found = [
            p for p in CATALOG
            if (include_discontinued or not p["discontinued"])
            and (not category or p["category"] == category)
            and (not q or q.lower() in (p["sku"] + " " + p["name"]).lower())
        ]
        return {"count": len(found), "results": found[offset:offset + limit]}

    def get_categories(self):
        self._check()
        return sorted({p["category"] for p in CATALOG})


@pytest.fixture
def engine():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    event.listen(engine, "connect", lambda c, _: c.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(engine)
    return engine


@pytest.fixture
def db(engine):
    with Session(engine, expire_on_commit=False) as s:
        yield s


@pytest.fixture
def data(db):
    a = Branch(code="MTY-01", name="Monterrey Centro")
    b = Branch(code="CDMX-01", name="CDMX Reforma")
    db.add_all([a, b])
    db.flush()
    db.add_all([
        User(username="admin", password_hash=hash_password("admin-pass"), role=UserRole.ADMIN),
        User(username="clerk", password_hash=hash_password("clerk-pass"), role=UserRole.COMMON, branch_id=a.id),
        User(username="other", password_hash=hash_password("other-pass"), role=UserRole.COMMON, branch_id=b.id),
    ])
    db.commit()
    return {"a": a, "b": b}


@pytest.fixture
def products():
    return FakeProducts()


@pytest.fixture
def client(engine, data, products):
    def override_db():
        with Session(engine, expire_on_commit=False) as s:
            yield s

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_products] = lambda: products
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


# ---------- helpers ----------
def token(client, url="/login"):
    return re.search(r'name="csrf_token" value="([^"]+)"', client.get(url).text).group(1)


def login(client, username, password):
    return client.post(
        "/login",
        data={"username": username, "password": password, "csrf_token": token(client)},
        follow_redirects=False,
    )


def post(client, url, data, page):
    """Submit a form the way a browser does: with the CSRF token of the page it came from."""
    return client.post(url, data={**data, "csrf_token": token(client, page)}, follow_redirects=False)


def user(db, username):
    db.expire_all()
    return db.scalars(select(User).where(User.username == username)).one()


def quantity(db, branch, sku):
    db.expire_all()
    row = db.scalars(select(Stock).where(Stock.branch_id == branch.id, Stock.product_sku == sku)).one_or_none()
    return row.quantity if row else None


# ---------- authentication ----------
@pytest.mark.parametrize("username,password,home", [
    ("admin", "admin-pass", "/admin/users"),
    ("clerk", "clerk-pass", "/stock"),
    ("CLERK", "clerk-pass", "/stock"),  # usernames are case-insensitive
])
def test_login_redirects_by_role(client, username, password, home):
    response = login(client, username, password)
    assert response.status_code == 303 and response.headers["location"] == home


def test_session_cookie_flags(client):
    cookie = login(client, "clerk", "clerk-pass").headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


@pytest.mark.parametrize("username,password", [("clerk", "wrong"), ("ghost", "clerk-pass")])
def test_bad_credentials_rejected_with_one_message(client, username, password):
    response = login(client, username, password)
    assert response.status_code == 401
    assert "Invalid username or password." in response.text
    assert client.get("/stock", follow_redirects=False).headers["location"] == "/login"


def test_deleted_user_cannot_log_in(client, db):
    user(db, "clerk").deleted_at = datetime.now(timezone.utc)
    db.commit()
    assert login(client, "clerk", "clerk-pass").status_code == 401


def test_deleted_user_loses_open_session(client, db):
    login(client, "clerk", "clerk-pass")
    assert client.get("/stock").status_code == 200
    user(db, "clerk").deleted_at = datetime.now(timezone.utc)
    db.commit()
    assert client.get("/stock", follow_redirects=False).headers["location"] == "/login"


def test_logout(client):
    login(client, "clerk", "clerk-pass")
    response = post(client, "/logout", {}, "/stock")
    assert response.headers["location"] == "/login"
    assert client.get("/stock", follow_redirects=False).headers["location"] == "/login"


def test_old_hash_is_upgraded_at_login(client, db):
    weak = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1)
    user(db, "clerk").password_hash = weak.hash("clerk-pass")
    db.commit()
    assert login(client, "clerk", "clerk-pass").headers["location"] == "/stock"
    upgraded = user(db, "clerk").password_hash
    assert upgraded.startswith("$argon2id$v=19$m=65536,t=3,p=4$")
    assert verify_password("clerk-pass", upgraded)
    assert client.get("/stock").status_code == 200  # the session follows the new hash


def test_post_without_csrf_token_is_rejected(client, db, data):
    login(client, "clerk", "clerk-pass")
    response = client.post("/stock/add", data={"sku": "HB-LAP-1001", "quantity": "1"})
    assert response.status_code == 403
    assert quantity(db, data["a"], "HB-LAP-1001") is None


# ---------- authorization: every route, generated from the app ----------
# New routes are picked up automatically, so one can't be added without a guard.
# (The OpenAPI schema is the public way to list them; /health is excluded from it.)
PUBLIC = {("GET", "/login"), ("POST", "/login"), ("POST", "/logout")}
ROUTES = sorted(
    (method.upper(), path) for path, ops in app.openapi()["paths"].items() for method in ops
)
PROTECTED = [r for r in ROUTES if r not in PUBLIC]
assert len(PROTECTED) >= 10, "route discovery broke: the authorization tests would be empty"


def call(client, method, path, page):
    url = path.replace("{user_id}", "1")
    if method == "GET":
        return client.get(url, follow_redirects=False)
    return post(client, url, {"sku": "HB-LAP-1001", "quantity": "1", "username": "x"}, page)


def test_every_route_is_classified():
    for method, path in ROUTES:
        assert (method, path) in PUBLIC or path == "/" or path.startswith(("/admin/", "/stock")), (
            f"{method} {path}: put it under /admin or /stock (guarded routers) or add it to PUBLIC"
        )


@pytest.mark.parametrize("method,path", PROTECTED)
def test_anonymous_is_sent_to_login_everywhere(client, method, path):
    response = call(client, method, path, "/login")
    assert response.status_code == 303 and response.headers["location"] == "/login"


@pytest.mark.parametrize("method,path", [r for r in PROTECTED if r[1].startswith("/stock")])
def test_admin_is_forbidden_on_every_stock_route(client, method, path):
    login(client, "admin", "admin-pass")
    assert call(client, method, path, "/admin/users").status_code == 403


@pytest.mark.parametrize("method,path", [r for r in PROTECTED if r[1].startswith("/admin/")])
def test_branch_user_is_forbidden_on_every_admin_route(client, method, path):
    login(client, "clerk", "clerk-pass")
    assert call(client, method, path, "/stock").status_code == 403


def test_user_service_refuses_non_admin_actor(db, data):
    clerk, other = user(db, "clerk"), user(db, "other")
    with pytest.raises(user_service.NotAllowed):
        user_service.create_user(db, clerk, "sneaky", "long-enough", clerk.branch_id)
    with pytest.raises(user_service.NotAllowed):
        user_service.update_user(db, clerk, other.id, "other", other.branch_id, "hijacked-pass")
    with pytest.raises(user_service.NotAllowed):
        user_service.soft_delete_user(db, clerk, other.id)


# ---------- authorization: specific cases ----------
def test_admin_gets_403_on_stock_routes(client, db, data):
    login(client, "admin", "admin-pass")
    assert client.get("/stock").status_code == 403
    response = post(client, "/stock/add", {"sku": "HB-LAP-1001", "quantity": "1"}, "/admin/users")
    assert response.status_code == 403
    assert quantity(db, data["a"], "HB-LAP-1001") is None


def test_branch_user_cannot_delete_users(client, db):
    login(client, "clerk", "clerk-pass")
    other = user(db, "other")
    assert post(client, f"/admin/users/{other.id}/delete", {}, "/stock").status_code == 403
    assert user(db, "other").is_active


# ---------- user management ----------
def test_admin_creates_branch_user_who_can_log_in(client, db, data):
    login(client, "admin", "admin-pass")
    response = post(client, "/admin/users/new",
                    {"username": "New.Clerk", "password": "long-enough", "branch_id": str(data["b"].id)},
                    "/admin/users/new")
    assert response.headers["location"] == "/admin/users"
    created = user(db, "new.clerk")
    assert created.role == UserRole.COMMON and created.branch_id == data["b"].id
    assert created.password_hash.startswith("$argon2id$")
    assert "new.clerk" in client.get("/admin/users").text

    client.cookies.clear()
    assert login(client, "new.clerk", "long-enough").headers["location"] == "/stock"


@pytest.mark.parametrize("form,message", [
    ({"username": "Clerk", "password": "long-enough", "branch_id": "1"}, "already taken"),
    ({"username": "x", "password": "long-enough", "branch_id": "1"}, "3-50 characters"),
    ({"username": "fresh", "password": "short", "branch_id": "1"}, "at least 8"),
    ({"username": "fresh", "password": "long-enough", "branch_id": ""}, "Choose a branch"),
    ({"username": "fresh", "password": "long-enough", "branch_id": "999"}, "does not exist"),
])
def test_create_user_validation(client, db, form, message):
    login(client, "admin", "admin-pass")
    response = post(client, "/admin/users/new", form, "/admin/users/new")
    assert response.status_code == 400 and message in response.text
    assert db.scalars(select(User).where(User.username == "fresh")).first() is None


def test_admin_changes_branch_and_password(client, db, data):
    clerk_client = TestClient(app)
    login(clerk_client, "clerk", "clerk-pass")

    login(client, "admin", "admin-pass")
    clerk = user(db, "clerk")
    response = post(client, f"/admin/users/{clerk.id}/edit",
                    {"username": "clerk", "branch_id": str(data["b"].id), "new_password": "brand-new-pass"},
                    f"/admin/users/{clerk.id}/edit")
    assert response.headers["location"] == "/admin/users"
    assert user(db, "clerk").branch_id == data["b"].id

    # The clerk's open session ends, the old password stops working, the new one works.
    assert clerk_client.get("/stock", follow_redirects=False).headers["location"] == "/login"
    assert login(clerk_client, "clerk", "clerk-pass").status_code == 401
    assert login(clerk_client, "clerk", "brand-new-pass").headers["location"] == "/stock"


def test_admin_keeps_session_after_changing_own_password(client, db):
    login(client, "admin", "admin-pass")
    admin = user(db, "admin")
    post(client, f"/admin/users/{admin.id}/edit",
         {"username": "admin", "new_password": "another-pass"}, f"/admin/users/{admin.id}/edit")
    assert client.get("/admin/users").status_code == 200


def test_admin_cannot_get_a_branch(client, db, data):
    login(client, "admin", "admin-pass")
    admin = user(db, "admin")
    response = post(client, f"/admin/users/{admin.id}/edit",
                    {"username": "admin", "branch_id": str(data["a"].id)}, f"/admin/users/{admin.id}/edit")
    assert response.status_code == 400
    assert user(db, "admin").branch_id is None


def test_soft_delete_keeps_the_row(client, db):
    login(client, "admin", "admin-pass")
    other = user(db, "other")
    response = post(client, f"/admin/users/{other.id}/delete", {}, "/admin/users")
    assert response.headers["location"] == "/admin/users"
    deleted = user(db, "other")
    assert deleted.deleted_at is not None
    assert "<td>other</td>" not in client.get("/admin/users").text
    assert "<td>other</td>" in client.get("/admin/users?show_deleted=true").text


def test_admin_cannot_be_deleted(client, db):
    login(client, "admin", "admin-pass")
    admin = user(db, "admin")
    post(client, f"/admin/users/{admin.id}/delete", {}, "/admin/users")
    assert user(db, "admin").is_active
    assert "can&#39;t be deleted" in client.get("/admin/users").text


# ---------- stock ----------
def test_add_and_remove_stock(client, db, data):
    login(client, "clerk", "clerk-pass")
    post(client, "/stock/add", {"sku": "hb-lap-1001", "quantity": "5"}, "/stock")
    post(client, "/stock/remove", {"sku": "HB-LAP-1001", "quantity": "2"}, "/stock")
    assert quantity(db, data["a"], "HB-LAP-1001") == 3
    page = client.get("/stock").text
    assert "Holberton Student Laptop 14" in page and "799.00 USD" in page


def test_branch_comes_from_session_not_form(client, db, data):
    login(client, "clerk", "clerk-pass")
    post(client, "/stock/add",
         {"sku": "HB-LAP-1001", "quantity": "4", "branch_id": str(data["b"].id)}, "/stock")
    assert quantity(db, data["a"], "HB-LAP-1001") == 4
    assert quantity(db, data["b"], "HB-LAP-1001") is None


def test_cannot_remove_more_than_available(client, db, data):
    login(client, "clerk", "clerk-pass")
    post(client, "/stock/add", {"sku": "HB-LAP-1001", "quantity": "2"}, "/stock")
    post(client, "/stock/remove", {"sku": "HB-LAP-1001", "quantity": "3"}, "/stock")
    assert quantity(db, data["a"], "HB-LAP-1001") == 2
    assert "only 2 available" in client.get("/stock").text


@pytest.mark.parametrize("form,message", [
    ({"sku": "HB-NOPE-0000", "quantity": "1"}, "does not exist in the Product API"),
    ({"sku": "HB-LAP-1001", "quantity": "0"}, "positive integer"),
    ({"sku": "HB-LAP-1001", "quantity": "-1"}, "positive integer"),
    ({"sku": "HB-LAP-1001", "quantity": "1.5"}, "positive integer"),
])
def test_invalid_add_is_rejected(client, db, data, form, message):
    login(client, "clerk", "clerk-pass")
    post(client, "/stock/add", form, "/stock")
    assert message in client.get("/stock").text
    assert quantity(db, data["a"], form["sku"]) is None


def test_add_fails_closed_when_product_api_is_down(client, db, data, products):
    login(client, "clerk", "clerk-pass")
    products.down = True
    post(client, "/stock/add", {"sku": "HB-LAP-1001", "quantity": "1"}, "/stock")
    assert quantity(db, data["a"], "HB-LAP-1001") is None
    assert "Nothing was added" in client.get("/stock").text


def test_stock_page_still_works_when_product_api_is_down(client, db, data, products):
    db.add(Stock(branch_id=data["a"].id, product_sku="HB-KBD-4101", quantity=7))
    db.commit()
    login(client, "clerk", "clerk-pass")
    products.down = True
    page = client.get("/stock")
    assert page.status_code == 200
    assert "HB-KBD-4101" in page.text and "names can&#39;t be shown" in page.text


def test_listing_shows_only_own_branch_with_stock(client, db, data):
    db.add_all([
        Stock(branch_id=data["a"].id, product_sku="HB-KBD-4101", quantity=7),
        Stock(branch_id=data["a"].id, product_sku="HB-LAP-1001", quantity=0),
        Stock(branch_id=data["b"].id, product_sku="HB-LAP-1002", quantity=9),
    ])
    db.commit()
    login(client, "clerk", "clerk-pass")
    table = client.get("/stock").text.split("Products in stock")[1]
    assert "HB-KBD-4101" in table
    assert "HB-LAP-1001" not in table  # zero rows are kept but not listed
    assert "HB-LAP-1002" not in table  # another branch's stock


def test_consult_stock(client, db, data):
    db.add_all([
        Stock(branch_id=data["a"].id, product_sku="HB-KBD-4101", quantity=7),
        Stock(branch_id=data["b"].id, product_sku="HB-LAP-1001", quantity=9),
    ])
    db.commit()
    login(client, "clerk", "clerk-pass")
    page = client.get("/stock", params={"sku": "hb-kbd-4101"}).text
    assert "<strong>7</strong> unit(s)" in page and "Ergo Keyboard" in page
    # Another branch's stock doesn't count for this branch.
    assert "<strong>0</strong> unit(s)" in client.get("/stock", params={"sku": "HB-LAP-1001"}).text


# ---------- Task 3: branch clarity, soft delete and stock, product catalog ----------
@pytest.mark.parametrize("url", ["/stock", "/stock/products"])
def test_stock_pages_say_which_branch(client, url):
    login(client, "clerk", "clerk-pass")
    page = client.get(url).text
    assert "You are operating on" in page and "MTY-01 · Monterrey Centro" in page


def test_messages_name_the_branch(client):
    login(client, "clerk", "clerk-pass")
    post(client, "/stock/add", {"sku": "HB-LAP-1001", "quantity": "2"}, "/stock")
    assert "Added 2 unit(s) of HB-LAP-1001 to MTY-01." in client.get("/stock").text
    post(client, "/stock/remove", {"sku": "HB-LAP-1001", "quantity": "1"}, "/stock")
    assert "Removed 1 unit(s) of HB-LAP-1001 from MTY-01." in client.get("/stock").text


def test_soft_delete_keeps_stock_records(client, db, data):
    clerk_client = TestClient(app)
    login(clerk_client, "clerk", "clerk-pass")
    post(clerk_client, "/stock/add", {"sku": "HB-LAP-1001", "quantity": "6"}, "/stock")

    login(client, "admin", "admin-pass")
    post(client, f"/admin/users/{user(db, 'clerk').id}/delete", {}, "/admin/users")

    assert user(db, "clerk").deleted_at is not None
    assert quantity(db, data["a"], "HB-LAP-1001") == 6  # the branch's stock is untouched
    assert login(TestClient(app), "clerk", "clerk-pass").status_code == 401


def test_moving_a_user_moves_their_work_not_the_stock(client, db, data):
    clerk_client = TestClient(app)
    login(clerk_client, "clerk", "clerk-pass")
    post(clerk_client, "/stock/add", {"sku": "HB-LAP-1001", "quantity": "3"}, "/stock")

    login(client, "admin", "admin-pass")
    clerk = user(db, "clerk")
    post(client, f"/admin/users/{clerk.id}/edit",
         {"username": "clerk", "branch_id": str(data["b"].id)}, f"/admin/users/{clerk.id}/edit")

    # Same session (no password change): the next request already works on CDMX-01.
    assert "CDMX-01 · CDMX Reforma" in clerk_client.get("/stock").text
    post(clerk_client, "/stock/add", {"sku": "HB-KBD-4101", "quantity": "1"}, "/stock")
    assert quantity(db, data["b"], "HB-KBD-4101") == 1
    assert quantity(db, data["a"], "HB-LAP-1001") == 3  # MTY-01 keeps its stock


def test_catalog_shows_api_details_and_branch_quantity(client, db, data):
    db.add(Stock(branch_id=data["a"].id, product_sku="HB-KBD-4101", quantity=7))
    db.commit()
    login(client, "clerk", "clerk-pass")
    page = client.get("/stock/products").text
    assert "Ergo Keyboard" in page and "59.50 USD" in page and "Holberton Tools Co." in page
    assert re.search(r"<code>HB-KBD-4101</code>.*?<strong>7</strong>", page, re.S)
    assert re.search(r"<code>HB-LAP-1001</code>.*?<strong>0</strong>", page, re.S)
    assert "Legacy Dongle" not in page  # discontinued hidden unless asked for
    assert "Legacy Dongle" in client.get("/stock/products?include_discontinued=true").text


def test_catalog_search_and_category(client):
    login(client, "clerk", "clerk-pass")
    page = client.get("/stock/products", params={"q": "ergo"}).text
    assert "Ergo Keyboard" in page and "Holberton Student Laptop" not in page
    page = client.get("/stock/products", params={"category": "Laptops"}).text
    assert "Holberton Student Laptop" in page and "Ergo Keyboard" not in page
    assert "No products match" in client.get("/stock/products", params={"q": "zzz"}).text


def test_catalog_when_product_api_is_down(client, products):
    login(client, "clerk", "clerk-pass")
    products.down = True
    page = client.get("/stock/products")
    assert page.status_code == 200 and "catalog can&#39;t be shown" in page.text


def test_add_from_catalog_returns_to_it(client, db, data):
    login(client, "clerk", "clerk-pass")
    response = post(client, "/stock/add",
                    {"sku": "HB-KBD-4101", "quantity": "2", "return_to": "/stock/products?q=ergo"},
                    "/stock/products?q=ergo")
    assert response.headers["location"] == "/stock/products?q=ergo"
    assert quantity(db, data["a"], "HB-KBD-4101") == 2


@pytest.mark.parametrize("target", ["https://evil.example/x", "//evil.example/x", "/admin/users", "/stockade"])
def test_return_to_cannot_leave_stock_pages(client, target):
    login(client, "clerk", "clerk-pass")
    response = post(client, "/stock/add", {"sku": "HB-KBD-4101", "quantity": "1", "return_to": target}, "/stock")
    assert response.headers["location"] == "/stock"


@pytest.mark.parametrize("url", ["/stock/products?page=abc", "/admin/users/abc/edit"])
def test_invalid_values_get_an_html_400(client, url):
    login(client, "admin" if "admin" in url else "clerk", "admin-pass" if "admin" in url else "clerk-pass")
    response = client.get(url)
    assert response.status_code == 400 and "Invalid request" in response.text
