"""The MCP tools through a real MCP client session (in-process), with the Product API mocked by respx."""
import asyncio
import re

import httpx
import pytest
import respx
from mcp import Client

from app.server import mcp

API = "http://products.test"
LAPTOP = {
    "id": 1, "sku": "HB-LAP-1001", "name": "Holberton Student Laptop 14",
    "description": "Training catalog item.", "category": "Laptops", "brand": "Holberton",
    "supplier_id": "SUP-HBT-001", "supplier_name": "Holberton Tools Co.", "unit_price": 799.0,
    "currency": "USD", "discontinued": False, "weight_kg": 1.35, "tags": ["student"],
    "updated_at": "2026-05-22T12:00:00Z", "supplier": {"id": "SUP-HBT-001", "email": "x@y.z"},
}
KEYBOARD = {**LAPTOP, "id": 6, "sku": "HB-KBD-4101", "name": "Mechanical Keyboard EN", "category": "Accessories"}
CATEGORIES = {"count": 2, "results": [{"name": "Accessories", "product_count": 9}, {"name": "Laptops", "product_count": 2}]}
ERROR_CODE = re.compile(
    r"(INVALID_ARGUMENT|PRODUCT_NOT_FOUND|PRODUCT_API_UNAVAILABLE|PRODUCT_API_ERROR|BRANCH_NOT_FOUND|STOCK_DB_UNAVAILABLE): "
)


def call(tool, args=None):
    async def run():
        async with Client(mcp) as client:
            return await client.call_tool(tool, args or {})
    return asyncio.run(run())


def error_text(result):
    assert result.is_error, result.structured_content
    text = result.content[0].text
    assert ERROR_CODE.search(text) or "validation error" in text, f"error without a clear code: {text}"
    return text


# ---------- tool definitions ----------
def test_tool_definitions():
    async def run():
        async with Client(mcp) as client:
            return {t.name: t for t in (await client.list_tools()).tools}
    tools = asyncio.run(run())
    assert set(tools) == {
        "list_products", "get_product", "list_categories",
        "list_branches", "get_product_stock", "get_branch_stock", "find_branches_for_order",
    }
    for tool in tools.values():
        assert tool.description and tool.output_schema, tool.name
        assert tool.annotations.read_only_hint is True
    assert tools["get_product"].input_schema["required"] == ["sku"]
    limit = tools["list_products"].input_schema["properties"]["limit"]
    assert (limit["minimum"], limit["maximum"]) == (1, 25)
    # Products are identified by SKU only; the API's numeric id is not exposed.
    assert "id" not in tools["get_product"].output_schema["properties"]


# ---------- listing ----------
@respx.mock
def test_list_products_success_and_paging():
    route = respx.get(f"{API}/api/v1/products").respond(
        200, json={"count": 3, "limit": 2, "offset": 0, "results": [LAPTOP, KEYBOARD]}
    )
    result = call("list_products", {"query": " lap ", "category": "Laptops", "limit": 2})
    assert not result.is_error
    data = result.structured_content
    assert data["total"] == 3 and data["has_more"] is True and data["next_offset"] == 2
    assert [p["sku"] for p in data["products"]] == ["HB-LAP-1001", "HB-KBD-4101"]
    assert set(data["products"][0]) == {"sku", "name", "category", "brand", "unit_price", "currency", "discontinued"}
    params = route.calls.last.request.url.params
    assert (params["q"], params["category"], params["limit"], params["offset"]) == ("lap", "Laptops", "2", "0")
    assert "include_discontinued" not in params


@respx.mock
def test_last_page_has_no_next_offset():
    respx.get(f"{API}/api/v1/products").respond(200, json={"count": 3, "results": [LAPTOP]})
    data = call("list_products", {"limit": 2, "offset": 2}).structured_content
    assert data["has_more"] is False and data["next_offset"] is None


@respx.mock
def test_empty_list_is_a_result_not_an_error():
    respx.get(f"{API}/api/v1/products").respond(200, json={"count": 0, "results": []})
    result = call("list_products", {"query": "spaceship"})
    assert not result.is_error and result.structured_content["total"] == 0
    assert result.structured_content["products"] == []


@respx.mock
def test_unknown_category_lists_valid_ones():
    respx.get(f"{API}/api/v1/products").respond(200, json={"count": 0, "results": []})
    respx.get(f"{API}/api/v1/categories").respond(200, json=CATEGORIES)
    text = error_text(call("list_products", {"category": "Spaceships"}))
    assert "INVALID_ARGUMENT: Unknown category 'Spaceships'" in text and "Accessories, Laptops" in text


@respx.mock
def test_known_category_with_no_match_is_not_an_error():
    respx.get(f"{API}/api/v1/products").respond(200, json={"count": 0, "results": []})
    respx.get(f"{API}/api/v1/categories").respond(200, json=CATEGORIES)
    assert not call("list_products", {"category": "laptops", "query": "zzz"}).is_error


@pytest.mark.parametrize("args", [{"limit": 0}, {"limit": 26}, {"offset": -1}, {"query": "x" * 101}])
def test_list_products_rejects_out_of_range_arguments(args):
    with respx.mock:  # no request may reach the API
        error_text(call("list_products", args))


@respx.mock
def test_list_categories():
    respx.get(f"{API}/api/v1/categories").respond(200, json=CATEGORIES)
    data = call("list_categories").structured_content
    assert data["categories"] == [{"name": "Accessories", "product_count": 9}, {"name": "Laptops", "product_count": 2}]


# ---------- details ----------
@respx.mock
def test_get_product_success_case_insensitive():
    respx.get(f"{API}/api/v1/products/HB-LAP-1001").respond(200, json=LAPTOP)
    result = call("get_product", {"sku": " hb-lap-1001 "})
    assert not result.is_error
    data = result.structured_content
    assert data["name"] == "Holberton Student Laptop 14" and data["supplier_name"] == "Holberton Tools Co."
    assert "id" not in data and "supplier" not in data  # unneeded API fields are dropped


@respx.mock
def test_get_product_not_found():
    respx.get(f"{API}/api/v1/products/HB-NOPE-0001").respond(404, json={"error": "not_found", "message": "Product not found."})
    text = error_text(call("get_product", {"sku": "HB-NOPE-0001"}))
    assert "PRODUCT_NOT_FOUND" in text and "list_products" in text


@respx.mock
def test_get_product_requires_exact_sku_match():
    # The API resolves other identifiers too; a different product coming back is "not found".
    respx.get(f"{API}/api/v1/products/HB-LAP-1001X").respond(200, json=LAPTOP)
    assert "PRODUCT_NOT_FOUND" in error_text(call("get_product", {"sku": "HB-LAP-1001X"}))


@pytest.mark.parametrize("sku,message", [
    ("1", "looks like a numeric id"),
    ("", "is not a valid SKU"),
    ("../health", "is not a valid SKU"),
    ("HB LAP", "is not a valid SKU"),
    ("search?q=x", "is not a valid SKU"),
])
def test_invalid_identifiers_never_reach_the_api(sku, message):
    with respx.mock:  # any request would fail the test: none is routed
        text = error_text(call("get_product", {"sku": sku}))
    assert "INVALID_ARGUMENT" in text and message in text


# ---------- Product API failures ----------
FAILURES = {
    "connection refused": dict(side_effect=httpx.ConnectError("refused")),
    "timeout": dict(side_effect=httpx.ReadTimeout("slow")),
    "503 (force_error)": dict(return_value=httpx.Response(503, json={"error": "supplier_unavailable", "message": "Forced simulation error."})),
    "500 html": dict(return_value=httpx.Response(500, text="<html>oops</html>")),
}
CALLS = [
    ("list_products", {}, r"/api/v1/products"),
    ("get_product", {"sku": "HB-LAP-1001"}, r"/api/v1/products/HB-LAP-1001"),
    ("list_categories", {}, r"/api/v1/categories"),
]


@pytest.mark.parametrize("failure", FAILURES)
@pytest.mark.parametrize("tool,args,path", CALLS)
def test_api_down_is_reported_clearly(tool, args, path, failure):
    with respx.mock:
        respx.get(url__regex=API + path + r"(\?.*)?$").mock(**FAILURES[failure])
        text = error_text(call(tool, args))
    assert "PRODUCT_API_UNAVAILABLE" in text and "do not guess" in text
    if failure == "503 (force_error)":
        assert "HTTP 503 (Forced simulation error.)" in text
    if failure == "timeout":
        assert "did not answer within 2 s" in text


@pytest.mark.parametrize("response,message", [
    (httpx.Response(400, json={"error": "bad_request", "message": "Bad limit."}), "HTTP 400 (Bad limit.)"),
    (httpx.Response(200, text="not json"), "not JSON"),
    (httpx.Response(200, json={"results": [{"sku": "HB-X"}]}), "unexpected format"),
])
def test_undocumented_answers_are_reported_clearly(response, message):
    with respx.mock:
        respx.get(f"{API}/api/v1/products").mock(return_value=response)
        text = error_text(call("list_products"))
    assert "PRODUCT_API_ERROR" in text and message in text
