"""HBntory Product MCP server: read-only tools over the Product API and the stock DB.

Run:  python -m app.server     (Streamable HTTP on http://MCP_HOST:MCP_PORT/mcp)

Tools return typed structures (their output schemas come from app/models.py).
A failure is never silent: it becomes a ToolError, which reaches the agent as
`is_error: true` with a message that starts with a stable code:

    INVALID_ARGUMENT          the agent passed something unusable; fix the call
    PRODUCT_NOT_FOUND         the SKU doesn't exist; search with list_products
    PRODUCT_API_UNAVAILABLE   the API is down, slow or failing; say so, don't guess
    PRODUCT_API_ERROR         the API answered in an undocumented way
    BRANCH_NOT_FOUND          no branch matches; the message lists the valid ones
    STOCK_DB_UNAVAILABLE      stock can't be read; say so, don't guess quantities
"""
from __future__ import annotations

import asyncio
import re
import sys
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import ToolAnnotations
from pydantic import Field
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.config import get_settings
from app.models import (
    Branch,
    BranchCoverage,
    BranchList,
    BranchQuantity,
    BranchStock,
    CategoryList,
    OrderCheck,
    OrderItem,
    OrderLine,
    Pickup,
    ProductDetail,
    ProductList,
    ProductStock,
    StockItem,
)
from app.orders import plan_order
from app.product_api import ProductApi, ProductApiError, ProductNotFound
from app.stock_db import StockDb, StockDbUnavailable

SKU_PATTERN = re.compile(r"^[A-Z0-9]+(-[A-Z0-9]+)*$")
MAX_PAGE = 25

INSTRUCTIONS = """\
Read-only access to the HBntory product catalog (the external Product API) and to the
stock of each HBntory branch.
- Products are identified by SKU (e.g. HB-LAP-1001). Find SKUs with list_products
  (it searches name, SKU, description and tags), then get full details with get_product.
- Stock: get_product_stock (one product, every branch), get_branch_stock (one branch),
  find_branches_for_order (which branch or branches can fill a list of products), list_branches.
- Answer only from tool results. If a tool returns an error ending in _UNAVAILABLE, tell the
  user that information is unavailable; never guess products, quantities or branches.
"""

READ_ONLY = ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=True)

mcp = MCPServer(name="hbntory-products", title="HBntory Product Catalog", instructions=INSTRUCTIONS)


MAX_ORDER_ITEMS = 20


def _api() -> ProductApi:
    return ProductApi()


def _db() -> StockDb:
    return StockDb()


def _invalid(message: str) -> ToolError:
    return ToolError(f"INVALID_ARGUMENT: {message}")


def normalize_sku(sku: str) -> str:
    value = sku.strip().upper()
    if value.isdigit():
        raise _invalid(
            f"'{sku}' looks like a numeric id. Products are identified by SKU (e.g. HB-LAP-1001); "
            "use list_products to find the SKU."
        )
    if not value or len(value) > 64 or not SKU_PATTERN.fullmatch(value):
        raise _invalid(f"'{sku}' is not a valid SKU. SKUs look like HB-LAP-1001.")
    return value


@mcp.tool(title="List or search products", annotations=READ_ONLY)
async def list_products(
    query: Annotated[
        str,
        Field(max_length=100, description="Optional search text, matched against name, SKU, description and tags."),
    ] = "",
    category: Annotated[
        str,
        Field(max_length=100, description="Optional exact category name (see list_categories), e.g. 'Laptops'."),
    ] = "",
    include_discontinued: Annotated[
        bool, Field(description="Also return products the supplier has discontinued.")
    ] = False,
    limit: Annotated[int, Field(ge=1, le=MAX_PAGE, description="Page size.")] = 10,
    offset: Annotated[int, Field(ge=0, description="How many matching products to skip (paging).")] = 0,
) -> ProductList:
    """List catalog products, optionally filtered by a search text and/or a category.

    Returns one page of short product summaries plus the total number of matches.
    Use get_product with a SKU from this list for the full description.
    """
    query, category = query.strip(), category.strip()
    api = _api()
    try:
        total, products = await api.list_products(query, category, include_discontinued, limit, offset)
        if total == 0 and category:
            known = [c.name for c in await api.list_categories()]
            if category.lower() not in (name.lower() for name in known):
                raise _invalid(f"Unknown category '{category}'. Valid categories: {', '.join(known)}.")
    except ProductApiError as exc:
        raise ToolError(str(exc)) from exc

    has_more = offset + len(products) < total
    return ProductList(
        total=total,
        offset=offset,
        limit=limit,
        has_more=has_more,
        next_offset=offset + len(products) if has_more else None,
        products=products,
    )


@mcp.tool(title="Get product details", annotations=READ_ONLY)
async def get_product(
    sku: Annotated[str, Field(max_length=64, description="The product SKU, e.g. HB-LAP-1001 (case-insensitive).")],
) -> ProductDetail:
    """Get the full details of one product by SKU: description, price, supplier, tags, and more."""
    sku = normalize_sku(sku)
    try:
        return await _api().get_product(sku)
    except ProductApiError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool(title="List product categories", annotations=READ_ONLY)
async def list_categories() -> CategoryList:
    """List the catalog's categories with how many products each has (useful for list_products' category filter)."""
    try:
        return CategoryList(categories=await _api().list_categories())
    except ProductApiError as exc:
        raise ToolError(str(exc)) from exc


# ---------- stock tools (read-only DB role) ----------
async def _branches(db: StockDb) -> list[Branch]:
    return [Branch(code=b.code, name=b.name, address=b.address) for b in await db.branches()]


def _resolve_branch(branches: list[Branch], text: str) -> Branch:
    """A branch by code (exact), or by a unique piece of its code, name or address ("Monterrey")."""
    needle = text.strip().lower()
    if not needle:
        raise _invalid("A branch code or name is required.")
    exact = [b for b in branches if b.code.lower() == needle]
    if exact:
        return exact[0]
    matches = [
        b for b in branches
        if needle in b.code.lower() or needle in b.name.lower() or needle in (b.address or "").lower()
    ]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise _invalid(f"'{text}' matches several branches: {', '.join(b.code for b in matches)}. Use a branch code.")
    listing = "; ".join(f"{b.code} ({b.name})" for b in branches)
    raise ToolError(f"BRANCH_NOT_FOUND: No branch matches '{text}'. Branches: {listing}.")


@mcp.tool(title="List branches", annotations=READ_ONLY)
async def list_branches() -> BranchList:
    """List HBntory's branches: code, name and address."""
    try:
        return BranchList(branches=await _branches(_db()))
    except StockDbUnavailable as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool(title="Stock of a product in every branch", annotations=READ_ONLY)
async def get_product_stock(
    sku: Annotated[str, Field(max_length=64, description="The product SKU, e.g. HB-LAP-1001.")],
) -> ProductStock:
    """How many units of one product each branch has (only branches with stock are listed)."""
    sku = normalize_sku(sku)
    db, api = _db(), _api()
    try:
        names = {b.code: b.name for b in await _branches(db)}
        rows = await db.stock_for_skus([sku])
    except StockDbUnavailable as exc:
        raise ToolError(str(exc)) from exc

    note, product_name = None, None
    try:
        product_name = (await api.get_product(sku)).name
    except ProductNotFound:
        if not rows:
            raise ToolError(
                f"PRODUCT_NOT_FOUND: No product with SKU '{sku}' exists in the catalog. "
                "Use list_products to find the right SKU."
            ) from None
        note = "This SKU is no longer in the Product API catalog; quantities are from the stock records."
    except ProductApiError:
        note = "Product details are unavailable (Product API down); quantities are from the stock records."

    branches = [
        BranchQuantity(branch=r.branch_code, branch_name=names[r.branch_code], quantity=r.quantity) for r in rows
    ]
    return ProductStock(
        sku=sku,
        product_name=product_name,
        total_quantity=sum(b.quantity for b in branches),
        branches=branches,
        note=note,
    )


@mcp.tool(title="Stock of one branch", annotations=READ_ONLY)
async def get_branch_stock(
    branch: Annotated[
        str, Field(max_length=100, description="Branch code (e.g. MTY-01) or a unique part of its name or city.")
    ],
) -> BranchStock:
    """List the products a branch has in stock, with quantities and product names."""
    db, api = _db(), _api()
    try:
        found = _resolve_branch(await _branches(db), branch)
        rows = await db.branch_stock(found.code)
    except StockDbUnavailable as exc:
        raise ToolError(str(exc)) from exc

    note, catalog = None, {}
    try:
        catalog = await api.catalog()
    except ProductApiError:
        note = "Product names are unavailable (Product API down); SKUs and quantities are from the stock records."
    items = [
        StockItem(
            sku=r.sku,
            name=catalog[r.sku].name if r.sku in catalog else None,
            category=catalog[r.sku].category if r.sku in catalog else None,
            quantity=r.quantity,
        )
        for r in rows
    ]
    return BranchStock(
        branch=found,
        product_count=len(items),
        total_units=sum(i.quantity for i in items),
        items=items,
        note=note,
    )


@mcp.tool(title="Find branches for a list of products", annotations=READ_ONLY)
async def find_branches_for_order(
    items: Annotated[
        list[OrderItem],
        Field(min_length=1, max_length=MAX_ORDER_ITEMS, description="The products and quantities wanted."),
    ],
) -> OrderCheck:
    """Check whether one branch can fill the whole list; if not, the fewest branches that together can.

    Also reports what each branch lacks, and any shortage even across all branches.
    """
    requested: dict[str, int] = {}
    for item in items:  # the same SKU twice is added up
        sku = normalize_sku(item.sku)
        requested[sku] = requested.get(sku, 0) + item.quantity

    db, api = _db(), _api()
    try:
        branches = await _branches(db)
        rows = await db.stock_for_skus(list(requested))
    except StockDbUnavailable as exc:
        raise ToolError(str(exc)) from exc

    note, catalog = None, None
    try:
        catalog = await api.catalog()
    except ProductApiError:
        note = "Product names couldn't be checked (Product API down); quantities are from the stock records."

    by_code = {b.code: b for b in branches}
    stock: dict[str, dict[str, int]] = {b.code: {} for b in branches}
    for r in rows:
        stock[r.branch_code][r.sku] = r.quantity
    plan = plan_order(requested, stock)

    def have(code: str, sku: str) -> int:
        return stock[code].get(sku, 0)

    return OrderCheck(
        fulfillable=plan.fulfillable,
        single_branch_options=[by_code[c] for c in plan.single_branches],
        split_plan=[
            Pickup(branch=a.branch, branch_name=by_code[a.branch].name, sku=a.sku, quantity=a.quantity)
            for a in plan.split
        ],
        shortages=plan.shortages,
        unknown_skus=[sku for sku in requested if catalog is not None and sku not in catalog],
        items=[
            OrderLine(
                sku=sku,
                name=catalog[sku].name if catalog and sku in catalog else None,
                requested=qty,
                available_total=sum(have(b.code, sku) for b in branches),
            )
            for sku, qty in requested.items()
        ],
        per_branch=[
            BranchCoverage(
                branch=b.code,
                branch_name=b.name,
                can_fill_all=all(have(b.code, s) >= q for s, q in requested.items()),
                missing={s: q - have(b.code, s) for s, q in requested.items() if have(b.code, s) < q},
            )
            for b in branches
        ],
        note=note,
    )


@mcp.custom_route("/health", methods=["GET"])
async def health(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def main() -> None:
    if sys.platform == "win32":  # local dev only: psycopg's async mode can't use the Proactor loop
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    settings = get_settings()
    hosts = [h.strip() for h in settings.mcp_allowed_hosts.split(",") if h.strip()]
    mcp.run(
        "streamable-http",
        host=settings.mcp_host,
        port=settings.mcp_port,
        # Each tool call is a self-contained request/response: no server push, no session state.
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            allowed_hosts=hosts,
            allowed_origins=[f"http://{h}" for h in hosts],
        ),
    )


if __name__ == "__main__":
    main()
