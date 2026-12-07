"""Minimal client for the external, read-only Product API."""
from __future__ import annotations

import httpx

from app.config import get_settings


class ProductServiceUnavailable(Exception):
    """The Product API could not be reached or answered with an error."""


class ProductClient:
    def __init__(self, base_url: str | None = None, timeout: float | None = None):
        settings = get_settings()
        self.base_url = (base_url or settings.product_api_url).rstrip("/")
        self.timeout = timeout or settings.product_api_timeout_s

    def _get(self, path: str, params: dict | None = None) -> httpx.Response:
        try:
            return httpx.get(f"{self.base_url}{path}", params=params, timeout=self.timeout)
        except httpx.HTTPError as exc:
            raise ProductServiceUnavailable(str(exc)) from exc

    def get_product(self, sku: str) -> dict | None:
        """Return the product dict, or None when the API answers 404."""
        response = self._get(f"/api/v1/products/{sku}")
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise ProductServiceUnavailable(
                f"Product API returned {response.status_code} for {sku}"
            )
        return response.json()

    def product_exists(self, sku: str) -> bool:
        # The API also looks products up by numeric id ("1" -> HB-LAP-1001), so only
        # an exact SKU match counts; otherwise stock rows could be keyed by an id.
        product = self.get_product(sku)
        return product is not None and str(product.get("sku", "")).upper() == sku.upper()

    def _get_json(self, path: str, params: dict | None = None) -> dict:
        response = self._get(path, params)
        if response.status_code != 200:
            raise ProductServiceUnavailable(f"Product API returned {response.status_code} for {path}")
        return response.json()

    def get_catalog(self) -> list[dict]:
        """Every product in the catalog, discontinued ones included (the API pages at 100)."""
        products: list[dict] = []
        while True:
            data = self._get_json(
                "/api/v1/products",
                params={"include_discontinued": "true", "limit": 100, "offset": len(products)},
            )
            page = data.get("results", [])
            products.extend(page)
            if not page or len(products) >= data.get("count", 0):
                return products

    def search_products(
        self,
        q: str = "",
        category: str = "",
        include_discontinued: bool = False,
        limit: int = 20,
        offset: int = 0,
    ) -> dict:
        """One page of products matching `q` (name, SKU, description or tag): {"count", "results"}."""
        params = {"limit": limit, "offset": offset, "sort": "sku"}
        if q:
            params["q"] = q
        if category:
            params["category"] = category
        if include_discontinued:
            params["include_discontinued"] = "true"
        return self._get_json("/api/v1/products", params=params)

    def get_categories(self) -> list[str]:
        return [c["name"] for c in self._get_json("/api/v1/categories").get("results", [])]
