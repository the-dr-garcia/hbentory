"""Idempotent seed: branches, the single admin, optional demo users, sample stock.

Usage (from backoffice/, after `alembic upgrade head`):
    ADMIN_PASSWORD=... [DEMO_USER_PASSWORD=...] python -m scripts.seed [--skip-product-check]

- Safe to run many times: existing rows are left untouched (no duplicated stock).
- Passwords come from environment variables and are stored only as argon2id hashes.
- Sample SKUs are validated against the Product API unless --skip-product-check.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.models import Branch, Stock, User, UserRole
from app.security import hash_password
from app.services import stock_service
from app.services.product_client import ProductClient

DATA_FILE = Path(__file__).with_name("seed_data.json")


class _NoCheckProducts(ProductClient):
    """Used with --skip-product-check (e.g. Product API not running yet)."""

    def product_exists(self, sku: str) -> bool:  # noqa: D401
        return True


def seed_branches(session: Session, branches: list[dict]) -> dict[str, Branch]:
    by_code: dict[str, Branch] = {}
    for item in branches:
        branch = session.scalars(select(Branch).where(Branch.code == item["code"])).one_or_none()
        if branch is None:
            branch = Branch(**item)
            session.add(branch)
            print(f"  + branch {item['code']}")
        by_code[item["code"]] = branch
    session.flush()
    return by_code


def seed_admin(session: Session, username: str, password: str | None) -> None:
    existing = session.scalars(select(User).where(User.role == UserRole.ADMIN)).one_or_none()
    if existing is not None:
        print(f"  = admin '{existing.username}' already exists")
        return
    if not password:
        sys.exit("ADMIN_PASSWORD is not set: refusing to create the admin without a password.")
    session.add(User(username=username, password_hash=hash_password(password), role=UserRole.ADMIN))
    print(f"  + admin '{username}'")


def seed_demo_users(session: Session, users: list[dict], branches: dict[str, Branch], password: str | None) -> None:
    if not password:
        print("  - DEMO_USER_PASSWORD not set: skipping demo branch users")
        return
    for item in users:
        if session.scalars(select(User).where(User.username == item["username"])).one_or_none():
            continue
        session.add(
            User(
                username=item["username"],
                password_hash=hash_password(password),
                role=UserRole.COMMON,
                branch_id=branches[item["branch"]].id,
            )
        )
        print(f"  + user '{item['username']}' -> {item['branch']}")


def seed_stock(session: Session, stock: dict, branches: dict[str, Branch], products: ProductClient) -> None:
    for code, items in stock.items():
        branch_id = branches[code].id
        for sku, qty in items.items():
            exists = session.scalars(
                select(Stock).where(Stock.branch_id == branch_id, Stock.product_sku == sku)
            ).one_or_none()
            if exists:
                continue
            # Reuses the real business rules (positive qty, valid branch, SKU in Product API).
            stock_service.add_stock_to_branch(session, branch_id, sku, qty, products)
            print(f"  + stock {code} {sku} x{qty}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-product-check", action="store_true")
    args = parser.parse_args()

    settings = get_settings()
    data = json.loads(DATA_FILE.read_text())
    products = _NoCheckProducts() if args.skip_product_check else ProductClient()

    with SessionLocal() as session, session.begin():
        print("Seeding branches...")
        branches = seed_branches(session, data["branches"])
        print("Seeding users...")
        seed_admin(session, settings.admin_username, settings.admin_password)
        seed_demo_users(session, data["demo_users"], branches, settings.demo_user_password)
        print("Seeding stock...")
        seed_stock(session, data["stock"], branches, products)
    print("Done.")


if __name__ == "__main__":
    main()
