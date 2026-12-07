"""Create or update the read-only DB role used by the Product MCP server's stock tools.

Usage (from backoffice/, after `alembic upgrade head`):
    MCP_DB_PASSWORD=... python -m scripts.readonly_role

The role can only SELECT from `branches` and `stock`: no `users` (password
hashes), no writes, and every transaction it opens is read-only. Idempotent:
running it again resets the password and the grants.
"""
from __future__ import annotations

import os
import sys

import psycopg
from psycopg import sql

from app.config import get_settings

ROLE = "hbntory_readonly"
READABLE_TABLES = ("branches", "stock")


def main() -> None:
    password = os.environ.get("MCP_DB_PASSWORD")
    if not password:
        print(f"  - MCP_DB_PASSWORD not set: skipping the {ROLE} role (stock tools won't work)")
        return

    url = get_settings().database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    role = sql.Identifier(ROLE)
    with psycopg.connect(url, autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ROLE,)).fetchone()
        if not exists:
            conn.execute(sql.SQL("CREATE ROLE {} LOGIN").format(role))
            print(f"  + role {ROLE}")
        # DDL can't take bind parameters; Literal quotes the password safely.
        conn.execute(sql.SQL("ALTER ROLE {} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}").format(
            role, sql.Literal(password)))
        conn.execute(sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(role))

        db = conn.info.dbname
        conn.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(role))
        conn.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(db), role))
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role))
        conn.execute(sql.SQL("GRANT SELECT ON {} TO {}").format(
            sql.SQL(", ").join(sql.Identifier(t) for t in READABLE_TABLES), role))
    print(f"  = {ROLE}: SELECT on {', '.join(READABLE_TABLES)} only, read-only transactions")


if __name__ == "__main__":
    try:
        main()
    except psycopg.Error as exc:
        sys.exit(f"Could not set up the {ROLE} role: {exc}")
