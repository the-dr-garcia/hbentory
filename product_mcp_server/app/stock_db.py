"""Read-only access to the HBntory stock tables.

Connects as `hbntory_readonly` (see backoffice/scripts/readonly_role.py), which
can only SELECT from `branches` and `stock`, and every transaction is opened
READ ONLY as well. The queries are fixed and parameterized: the agent chooses
which tool to call and with which SKU or branch, never the SQL.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import psycopg
from psycopg.rows import dict_row

from app.config import get_settings

logger = logging.getLogger(__name__)


class StockDbUnavailable(Exception):
    code = "STOCK_DB_UNAVAILABLE"

    def __init__(self, detail: str):
        super().__init__(
            f"{self.code}: Stock information could not be read ({detail}). "
            "Stock is unavailable right now: tell the user so and do not guess quantities."
        )


@dataclass(frozen=True)
class BranchRow:
    code: str
    name: str
    address: str | None


@dataclass(frozen=True)
class StockRow:
    branch_code: str
    sku: str
    quantity: int


class StockDb:
    def __init__(self, url: str | None = None):
        self.url = url or get_settings().stock_database_url

    async def _fetch(self, query: str, params: tuple = ()) -> list[dict]:
        if not self.url:
            raise StockDbUnavailable("STOCK_DATABASE_URL is not configured")
        try:
            async with await psycopg.AsyncConnection.connect(
                self.url, connect_timeout=5, row_factory=dict_row
            ) as conn:
                await conn.set_read_only(True)
                async with conn.cursor() as cur:
                    await cur.execute(query, params)
                    return await cur.fetchall()
        except psycopg.Error as exc:
            # The agent gets the short form; the operator gets the full reason in the log.
            logger.warning("Stock DB query failed: %r", exc)
            raise StockDbUnavailable(type(exc).__name__) from None

    async def branches(self) -> list[BranchRow]:
        rows = await self._fetch("SELECT code, name, address FROM branches ORDER BY code")
        return [BranchRow(**r) for r in rows]

    async def stock_for_skus(self, skus: list[str]) -> list[StockRow]:
        """Rows with quantity > 0 for these SKUs, in every branch."""
        rows = await self._fetch(
            """SELECT b.code AS branch_code, s.product_sku AS sku, s.quantity
                 FROM stock s JOIN branches b ON b.id = s.branch_id
                WHERE s.product_sku = ANY(%s) AND s.quantity > 0
                ORDER BY b.code, s.product_sku""",
            (skus,),
        )
        return [StockRow(**r) for r in rows]

    async def branch_stock(self, branch_code: str) -> list[StockRow]:
        """Rows with quantity > 0 in one branch."""
        rows = await self._fetch(
            """SELECT b.code AS branch_code, s.product_sku AS sku, s.quantity
                 FROM stock s JOIN branches b ON b.id = s.branch_id
                WHERE b.code = %s AND s.quantity > 0
                ORDER BY s.product_sku""",
            (branch_code,),
        )
        return [StockRow(**r) for r in rows]
