"""Async client for the external Product API, with a closed set of failures.

Every way a call can go wrong ends in one of the ProductApiError subclasses
below, each with a message written for the AI agent to read. Nothing fails
silently, and no raw stack trace or HTML error page reaches the agent.
"""
from __future__ import annotations

import httpx
from pydantic import ValidationError

from app.config import get_settings
from app.models import Category, ProductDetail, ProductSummary


class ProductApiError(Exception):
    """Base class. `code` is a stable, machine-readable label; str(exc) is the full message."""

    code = "PRODUCT_API_ERROR"

    def __init__(self, message: str):
        super().__init__(f"{self.code}: {message}")


class ProductNotFound(ProductApiError):
    code = "PRODUCT_NOT_FOUND"


class ProductApiUnavailable(ProductApiError):
    """Connection refused, DNS failure, timeout, or a 5xx answer."""

    code = "PRODUCT_API_UNAVAILABLE"


class ProductApiBadResponse(ProductApiError):
    """The API answered, but not in the documented way (unexpected status or body)."""

    code = "PRODUCT_API_ERROR"


UNAVAILABLE_HINT = "Product information is unavailable right now: tell the user so and do not guess."


class ProductApi:
    def __init__(self, base_url: str | None = None, timeout: float | None = None):
        settings = get_settings()
        self.base_url = (base_url or settings.product_api_url).rstrip("/")
        self.timeout = timeout or settings.product_api_timeout_s

    async def _get(self, path: str, params: dict | None = None) -> httpx.Response:
        try:
            async with httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout) as client:
                response = await client.get(path, params=params)
        except httpx.TimeoutException:
            raise ProductApiUnavailable(
                f"The Product API did not answer within {self.timeout:g} s. {UNAVAILABLE_HINT}"
            ) from None
        except httpx.HTTPError as exc:
            raise ProductApiUnavailable(
                f"The Product API could not be reached ({type(exc).__name__}). {UNAVAILABLE_HINT}"
            ) from None
        if response.status_code >= 500:
            raise ProductApiUnavailable(
                f"The Product API failed with HTTP {response.status_code}"
                f"{_api_message(response)}. {UNAVAILABLE_HINT}"
            )
        return response

    @staticmethod
    def _json(response: httpx.Response) -> dict:
        try:
            data = response.json()
        except ValueError:
            raise ProductApiBadResponse("The Product API returned a body that is not JSON.") from None
        if not isinstance(data, dict):
            raise ProductApiBadResponse("The Product API returned an unexpected JSON shape.")
        return data

    def _expect_ok(self, response: httpx.Response) -> dict:
        if response.status_code != 200:
            raise ProductApiBadResponse(
                f"The Product API answered HTTP {response.status_code}{_api_message(response)}."
            )
        return self._json(response)

    async def list_products(
        self, query: str, category: str, include_discontinued: bool, limit: int, offset: int
    ) -> tuple[int, list[ProductSummary]]:
        params: dict = {"limit": limit, "offset": offset}
        if query:
            params["q"] = query
        if category:
            params["category"] = category
        if include_discontinued:
            params["include_discontinued"] = "true"
        data = self._expect_ok(await self._get("/api/v1/products", params))
        try:
            products = [ProductSummary.model_validate(p) for p in data.get("results", [])]
            return int(data.get("count", len(products))), products
        except (ValidationError, TypeError, ValueError):
            raise ProductApiBadResponse("The Product API returned products in an unexpected format.") from None

    async def catalog(self) -> dict[str, ProductSummary]:
        """Every product (discontinued included) by SKU, for naming stock rows. Pages at 100."""
        products: dict[str, ProductSummary] = {}
        while True:
            total, page = await self.list_products("", "", True, 100, len(products))
            products.update((p.sku, p) for p in page)
            if not page or len(products) >= total:
                return products

    async def get_product(self, sku: str) -> ProductDetail:
        response = await self._get(f"/api/v1/products/{sku}")
        if response.status_code == 404:
            raise ProductNotFound(
                f"No product with SKU '{sku}' exists in the catalog. Check the SKU, "
                "or call list_products with a search query to find the right one."
            )
        data = self._expect_ok(response)
        # The API also resolves numeric ids and other paths; only an exact SKU match counts.
        if str(data.get("sku", "")).upper() != sku:
            raise ProductNotFound(f"No product with SKU '{sku}' exists in the catalog.")
        try:
            return ProductDetail.model_validate(data)
        except ValidationError:
            raise ProductApiBadResponse(f"The Product API returned product {sku} in an unexpected format.") from None

    async def list_categories(self) -> list[Category]:
        data = self._expect_ok(await self._get("/api/v1/categories"))
        try:
            return [Category.model_validate(c) for c in data.get("results", [])]
        except ValidationError:
            raise ProductApiBadResponse("The Product API returned categories in an unexpected format.") from None


def _api_message(response: httpx.Response) -> str:
    """The API's own error message, when it sent one in its documented {error, message} shape."""
    try:
        message = response.json().get("message")
    except (ValueError, AttributeError):
        return ""
    return f" ({str(message)[:200]})" if message else ""
