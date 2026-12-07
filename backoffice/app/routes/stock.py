"""Stock pages for branch users. Every route works on the session user's own branch only."""
from __future__ import annotations

from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.deps import get_db, get_products, require_common, verify_csrf
from app.models import User
from app.services import stock_service
from app.services.product_client import ProductClient, ProductServiceUnavailable
from app.services.stock_service import StockError
from app.templating import flash, render

router = APIRouter(prefix="/stock", dependencies=[Depends(verify_csrf), Depends(require_common)])

STOCK_URL = "/stock"
API_DOWN = "The Product API is unavailable right now"
PAGE_SIZE = 20


def _back_to(return_to: str) -> str:
    """Where to go after a form: only back to one of our own stock pages (no open redirect)."""
    parts = urlsplit(return_to)
    if parts.scheme or parts.netloc or not (parts.path == STOCK_URL or parts.path.startswith(f"{STOCK_URL}/")):
        return STOCK_URL
    return return_to


@router.get("")
def stock_page(
    request: Request,
    sku: str | None = None,
    user: User = Depends(require_common),
    db: Session = Depends(get_db),
    products: ProductClient = Depends(get_products),
):
    rows = stock_service.list_my_stock(db, user)

    # Product details are never stored, so they're fetched live. If the API is
    # down, the page still works and shows SKUs and quantities only.
    try:
        catalog = {p["sku"]: p for p in products.get_catalog()}
        catalog_error = None
    except ProductServiceUnavailable:
        catalog, catalog_error = {}, f"{API_DOWN}, so product names can't be shown."

    consult = None
    if sku:
        try:
            normalized = stock_service.normalize_sku(sku)
            consult = {
                "sku": normalized,
                "quantity": stock_service.consult_stock(db, user, normalized),
                "product": catalog.get(normalized),
            }
        except StockError as exc:
            consult = {"sku": sku, "error": str(exc)}

    return render(
        request,
        "stock/index.html",
        {
            "branch": user.branch,
            "rows": rows,
            "catalog": catalog,
            "catalog_error": catalog_error,
            "orderable": sorted(
                (p for p in catalog.values() if not p.get("discontinued")), key=lambda p: p["sku"]
            ),
            "consult": consult,
        },
        user=user,
    )


@router.get("/products")
def product_catalog(
    request: Request,
    q: str = "",
    category: str = "",
    include_discontinued: bool = False,
    page: int = 1,
    user: User = Depends(require_common),
    db: Session = Depends(get_db),
    products: ProductClient = Depends(get_products),
):
    """Browse and search the Product API, next to this branch's quantity of each product."""
    q, page = q.strip()[:100], max(page, 1)
    results, count, categories, error = [], 0, [], None
    try:
        data = products.search_products(
            q, category, include_discontinued, limit=PAGE_SIZE, offset=(page - 1) * PAGE_SIZE
        )
        results, count = data.get("results", []), data.get("count", 0)
        categories = products.get_categories()
    except ProductServiceUnavailable:
        error = f"{API_DOWN}, so the catalog can't be shown. Try again in a moment."

    branch_id = stock_service.branch_of(user)
    quantities = {
        r.product_sku: r.quantity
        for r in stock_service.list_branch_stock(db, branch_id, only_available=False)
    }
    return render(
        request,
        "stock/products.html",
        {
            "branch": user.branch,
            "results": results,
            "count": count,
            "quantities": quantities,
            "categories": categories,
            "error": error,
            "q": q,
            "category": category,
            "include_discontinued": include_discontinued,
            "page": page,
            "pages": max((count + PAGE_SIZE - 1) // PAGE_SIZE, 1),
            "here": str(request.url.path) + (f"?{request.url.query}" if request.url.query else ""),
        },
        user=user,
    )


@router.post("/add")
def add_stock(
    request: Request,
    sku: Annotated[str, Form()] = "",
    quantity: Annotated[str, Form()] = "",
    return_to: Annotated[str, Form()] = STOCK_URL,
    user: User = Depends(require_common),
    db: Session = Depends(get_db),
    products: ProductClient = Depends(get_products),
):
    # No branch field is read: the branch is always the session user's.
    try:
        row = stock_service.add_stock(db, user, sku, quantity, products)
        db.commit()
    except StockError as exc:
        db.rollback()
        flash(request, str(exc), "error")
    except ProductServiceUnavailable:
        db.rollback()
        flash(request, f"{API_DOWN}, so the product can't be verified. Nothing was added.", "error")
    else:
        flash(
            request,
            f"Added {int(quantity)} unit(s) of {row.product_sku} to {user.branch.code}. "
            f"{row.quantity} in stock now.",
        )
    return RedirectResponse(_back_to(return_to), status_code=303)


@router.post("/remove")
def remove_stock(
    request: Request,
    sku: Annotated[str, Form()] = "",
    quantity: Annotated[str, Form()] = "",
    user: User = Depends(require_common),
    db: Session = Depends(get_db),
):
    try:
        row = stock_service.remove_stock(db, user, sku, quantity)
        db.commit()
    except StockError as exc:
        db.rollback()
        flash(request, str(exc), "error")
    else:
        flash(
            request,
            f"Removed {int(quantity)} unit(s) of {row.product_sku} from {user.branch.code}. "
            f"{row.quantity} in stock now.",
        )
    return RedirectResponse(STOCK_URL, status_code=303)
