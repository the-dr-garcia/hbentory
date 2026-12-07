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

    def get_product(self, sku: str) -> dict | None:
        """Return the product dict, or None when the API answers 404."""
        url = f"{self.base_url}/api/v1/products/{sku}"
        try:
            response = httpx.get(url, timeout=self.timeout)
        except httpx.HTTPError as exc:
            raise ProductServiceUnavailable(str(exc)) from exc
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise ProductServiceUnavailable(
                f"Product API returned {response.status_code} for {sku}"
            )
        return response.json()

    def product_exists(self, sku: str) -> bool:
        return self.get_product(sku) is not None
