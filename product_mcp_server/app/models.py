"""Tool output structures. They become each tool's MCP `outputSchema`.

Only fields useful to the agent are exposed. The numeric product id is left out
on purpose: the rest of HBntory (stock rows, the Backoffice) identifies products
by SKU, so the agent should only ever see and pass SKUs.
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _FromApi(BaseModel):
    model_config = ConfigDict(extra="ignore")  # the API's other fields are dropped


class ProductSummary(_FromApi):
    sku: str = Field(description="Product identifier, e.g. HB-LAP-1001. Use it with get_product.")
    name: str
    category: str
    brand: str
    unit_price: float
    currency: str
    discontinued: bool


class ProductDetail(ProductSummary):
    description: str
    supplier_name: str
    weight_kg: float | None = None
    tags: list[str] = []
    updated_at: str = Field(description="When the supplier last changed this product (ISO 8601).")


class ProductList(BaseModel):
    total: int = Field(description="How many products match in total, across all pages.")
    offset: int
    limit: int
    has_more: bool = Field(description="True when more matching products exist after this page.")
    next_offset: int | None = Field(description="Pass as `offset` to get the next page, if has_more.")
    products: list[ProductSummary]


class Category(_FromApi):
    name: str
    product_count: int = Field(description="Products in this category, discontinued ones included.")


class CategoryList(BaseModel):
    categories: list[Category]


# ---------- stock tools ----------
class Branch(BaseModel):
    code: str = Field(description="Branch code, e.g. MTY-01.")
    name: str
    address: str | None = None


class BranchList(BaseModel):
    branches: list[Branch]


class BranchQuantity(BaseModel):
    branch: str = Field(description="Branch code.")
    branch_name: str
    quantity: int


class ProductStock(BaseModel):
    sku: str
    product_name: str | None = Field(description="From the Product API; null if it couldn't be reached.")
    total_quantity: int = Field(description="Units across all branches.")
    branches: list[BranchQuantity] = Field(description="Only branches that have at least one unit.")
    note: str | None = None


class StockItem(BaseModel):
    sku: str
    name: str | None = Field(description="From the Product API; null if it couldn't be reached.")
    category: str | None = None
    quantity: int


class BranchStock(BaseModel):
    branch: Branch
    product_count: int
    total_units: int
    items: list[StockItem] = Field(description="Products with at least one unit in this branch.")
    note: str | None = None


class OrderItem(BaseModel):
    sku: str = Field(max_length=64, description="Product SKU, e.g. HB-LAP-1001.")
    quantity: int = Field(ge=1, le=10000, description="Units wanted.")


class OrderLine(BaseModel):
    sku: str
    name: str | None
    requested: int
    available_total: int = Field(description="Units across all branches.")


class BranchCoverage(BaseModel):
    branch: str
    branch_name: str
    can_fill_all: bool
    missing: dict[str, int] = Field(description="SKU -> units this branch lacks for the request.")


class Pickup(BaseModel):
    branch: str
    branch_name: str
    sku: str
    quantity: int


class OrderCheck(BaseModel):
    fulfillable: bool = Field(description="True if the whole list can be filled (by one branch or several).")
    single_branch_options: list[Branch] = Field(description="Branches that can fill the whole list alone.")
    split_plan: list[Pickup] = Field(
        description="When no single branch can: the fewest branches that together can, and what to take "
        "from each. When even all branches together can't: everything available."
    )
    shortages: dict[str, int] = Field(description="SKU -> units missing even across all branches.")
    unknown_skus: list[str] = Field(description="Requested SKUs that don't exist in the catalog.")
    items: list[OrderLine]
    per_branch: list[BranchCoverage]
    note: str | None = None
