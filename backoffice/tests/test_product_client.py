"""ProductClient against a mocked Product API (respx)."""
import httpx
import pytest
import respx

from app.services.product_client import ProductClient, ProductServiceUnavailable

BASE = "http://products.test"
LAPTOP = {"id": 1, "sku": "HB-LAP-1001", "name": "Holberton Student Laptop 14"}


@pytest.fixture
def client():
    return ProductClient(base_url=BASE, timeout=1)


@respx.mock
def test_product_exists_by_sku(client):
    respx.get(f"{BASE}/api/v1/products/HB-LAP-1001").respond(200, json=LAPTOP)
    respx.get(f"{BASE}/api/v1/products/HB-NOPE-0000").respond(404, json={"error": "not_found"})
    assert client.product_exists("HB-LAP-1001")
    assert not client.product_exists("HB-NOPE-0000")


@respx.mock
def test_numeric_id_is_not_a_sku(client):
    # The API resolves "1" to HB-LAP-1001; stock must never be keyed by an id.
    respx.get(f"{BASE}/api/v1/products/1").respond(200, json=LAPTOP)
    assert not client.product_exists("1")


@respx.mock
def test_server_error_and_network_error_are_unavailable(client):
    respx.get(f"{BASE}/api/v1/products/HB-LAP-1001").respond(503, json={"error": "supplier_unavailable"})
    with pytest.raises(ProductServiceUnavailable):
        client.get_product("HB-LAP-1001")
    respx.get(f"{BASE}/api/v1/products/HB-LAP-1002").mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(ProductServiceUnavailable):
        client.get_product("HB-LAP-1002")


@respx.mock
def test_catalog_reads_every_page(client):
    products = [{"sku": f"HB-T-{i:04d}"} for i in range(150)]

    def page(request):
        offset = int(request.url.params["offset"])
        assert request.url.params["include_discontinued"] == "true"
        return httpx.Response(200, json={"count": 150, "results": products[offset:offset + 100]})

    respx.get(f"{BASE}/api/v1/products").mock(side_effect=page)
    assert client.get_catalog() == products


@respx.mock
def test_search_sends_filters(client):
    route = respx.get(f"{BASE}/api/v1/products").respond(200, json={"count": 1, "results": [LAPTOP]})
    assert client.search_products("lap", "Laptops", True, limit=20, offset=40)["results"] == [LAPTOP]
    params = route.calls.last.request.url.params
    assert (params["q"], params["category"], params["include_discontinued"], params["offset"]) == (
        "lap", "Laptops", "true", "40"
    )


@respx.mock
def test_categories(client):
    respx.get(f"{BASE}/api/v1/categories").respond(
        200, json={"count": 2, "results": [{"name": "Audio", "product_count": 2}, {"name": "Laptops", "product_count": 2}]}
    )
    assert client.get_categories() == ["Audio", "Laptops"]
