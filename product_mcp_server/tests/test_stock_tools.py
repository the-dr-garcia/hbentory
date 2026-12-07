"""Stock tools through an MCP client session, with a fake stock DB and a mocked Product API."""
import asyncio

import pytest
import respx
from mcp import Client

import app.server as server
from app.server import mcp
from app.stock_db import BranchRow, StockDbUnavailable, StockRow

API = "http://products.test"
BRANCHES = [
    BranchRow("CDMX-01", "CDMX Reforma", "Paseo de la Reforma 250, CDMX"),
    BranchRow("GDL-01", "Guadalajara Chapultepec", "Av. Chapultepec 80, Guadalajara"),
    BranchRow("MTY-01", "Monterrey Centro", "Av. Constitucion 100, Monterrey"),
]
ROWS = [
    StockRow("CDMX-01", "HB-KBD-4101", 4), StockRow("CDMX-01", "HB-LAP-1001", 2),
    StockRow("MTY-01", "HB-KBD-4101", 10), StockRow("MTY-01", "HB-LAP-1001", 14),
    StockRow("GDL-01", "HB-USB-7201", 20),
]
CATALOG = [
    {"sku": "HB-KBD-4101", "name": "Mechanical Keyboard EN", "category": "Accessories", "brand": "Campus",
     "unit_price": 74.0, "currency": "USD", "discontinued": False},
    {"sku": "HB-LAP-1001", "name": "Holberton Student Laptop 14", "category": "Laptops", "brand": "Holberton",
     "unit_price": 799.0, "currency": "USD", "discontinued": False},
    {"sku": "HB-USB-7201", "name": "USB Drive 64GB", "category": "Storage", "brand": "Campus",
     "unit_price": 9.0, "currency": "USD", "discontinued": False},
]
DETAIL = {**CATALOG[0], "description": "d", "supplier_name": "s", "updated_at": "2026-01-01"}


class FakeDb:
    def __init__(self, down=False):
        self.down = down

    def _check(self):
        if self.down:
            raise StockDbUnavailable("OperationalError")

    async def branches(self):
        self._check()
        return BRANCHES

    async def stock_for_skus(self, skus):
        self._check()
        return [r for r in ROWS if r.sku in skus]

    async def branch_stock(self, code):
        self._check()
        return [r for r in ROWS if r.branch_code == code]


@pytest.fixture
def db(monkeypatch):
    fake = FakeDb()
    monkeypatch.setattr(server, "_db", lambda: fake)
    return fake


@pytest.fixture
def api():
    with respx.mock(assert_all_called=False) as router:
        router.get(f"{API}/api/v1/products").respond(200, json={"count": 3, "results": CATALOG})
        router.get(f"{API}/api/v1/products/HB-KBD-4101").respond(200, json=DETAIL)
        router.get(url__regex=rf"{API}/api/v1/products/HB-[A-Z]+-\d+").respond(404, json={"error": "not_found"})
        yield router


def call(tool, args=None):
    async def run():
        async with Client(mcp) as client:
            return await client.call_tool(tool, args or {})
    return asyncio.run(run())


def test_list_branches(db):
    data = call("list_branches").structured_content
    assert [b["code"] for b in data["branches"]] == ["CDMX-01", "GDL-01", "MTY-01"]
    assert "id" not in data["branches"][0]  # internal ids stay internal


def test_product_stock_across_branches(db, api):
    data = call("get_product_stock", {"sku": "hb-kbd-4101"}).structured_content
    assert data["product_name"] == "Mechanical Keyboard EN" and data["total_quantity"] == 14
    assert [(b["branch"], b["quantity"]) for b in data["branches"]] == [("CDMX-01", 4), ("MTY-01", 10)]


def test_product_stock_unknown_sku(db, api):
    result = call("get_product_stock", {"sku": "HB-NOPE-0001"})
    assert result.is_error and "PRODUCT_NOT_FOUND" in result.content[0].text


def test_product_stock_when_product_api_is_down_still_gives_quantities(db):
    with respx.mock:
        respx.get(url__regex=rf"{API}/.*").respond(503, json={"message": "down"})
        data = call("get_product_stock", {"sku": "HB-KBD-4101"}).structured_content
    assert data["total_quantity"] == 14 and data["product_name"] is None and "unavailable" in data["note"]


@pytest.mark.parametrize("text", ["GDL-01", "gdl-01", "Guadalajara", "chapultepec"])
def test_branch_stock_by_code_or_name(db, api, text):
    data = call("get_branch_stock", {"branch": text}).structured_content
    assert data["branch"]["code"] == "GDL-01"
    assert data["items"] == [{"sku": "HB-USB-7201", "name": "USB Drive 64GB", "category": "Storage", "quantity": 20}]


def test_branch_not_found_lists_branches(db):
    result = call("get_branch_stock", {"branch": "Cancun"})
    assert result.is_error
    assert "BRANCH_NOT_FOUND" in result.content[0].text and "MTY-01 (Monterrey Centro)" in result.content[0].text


def test_ambiguous_branch(db):
    result = call("get_branch_stock", {"branch": "01"})
    assert result.is_error and "matches several branches" in result.content[0].text


def test_order_single_branch(db, api):
    data = call("find_branches_for_order", {"items": [
        {"sku": "HB-LAP-1001", "quantity": 3}, {"sku": "hb-kbd-4101", "quantity": 2},
    ]}).structured_content
    assert data["fulfillable"] and [b["code"] for b in data["single_branch_options"]] == ["MTY-01"]
    assert data["split_plan"] == [] and data["unknown_skus"] == []
    coverage = {b["branch"]: b for b in data["per_branch"]}
    assert coverage["CDMX-01"]["missing"] == {"HB-LAP-1001": 1}


def test_order_split_and_duplicate_lines_add_up(db, api):
    data = call("find_branches_for_order", {"items": [
        {"sku": "HB-LAP-1001", "quantity": 10}, {"sku": "HB-LAP-1001", "quantity": 5},
        {"sku": "HB-USB-7201", "quantity": 1},
    ]}).structured_content
    assert data["fulfillable"] and data["single_branch_options"] == []
    assert data["items"][0]["requested"] == 15
    assert {(p["branch"], p["sku"], p["quantity"]) for p in data["split_plan"]} == {
        ("MTY-01", "HB-LAP-1001", 14), ("CDMX-01", "HB-LAP-1001", 1), ("GDL-01", "HB-USB-7201", 1),
    }


def test_order_shortage_and_unknown_sku(db, api):
    data = call("find_branches_for_order", {"items": [
        {"sku": "HB-LAP-1001", "quantity": 20}, {"sku": "HB-NOPE-0001", "quantity": 1},
    ]}).structured_content
    assert not data["fulfillable"]
    assert data["shortages"] == {"HB-LAP-1001": 4, "HB-NOPE-0001": 1}
    assert data["unknown_skus"] == ["HB-NOPE-0001"]


@pytest.mark.parametrize("items", [[], [{"sku": "HB-LAP-1001", "quantity": 0}], [{"sku": "1", "quantity": 1}],
                                   [{"sku": "HB-LAP-1001", "quantity": 1}] * 21])
def test_order_rejects_bad_input(db, items):
    assert call("find_branches_for_order", {"items": items}).is_error


@pytest.mark.parametrize("tool,args", [
    ("list_branches", {}),
    ("get_product_stock", {"sku": "HB-KBD-4101"}),
    ("get_branch_stock", {"branch": "MTY-01"}),
    ("find_branches_for_order", {"items": [{"sku": "HB-KBD-4101", "quantity": 1}]}),
])
def test_stock_db_down_is_reported_clearly(monkeypatch, tool, args):
    monkeypatch.setattr(server, "_db", lambda: FakeDb(down=True))
    result = call(tool, args)
    assert result.is_error
    assert "STOCK_DB_UNAVAILABLE" in result.content[0].text and "do not guess" in result.content[0].text
