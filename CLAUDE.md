# HBntory: Inventory Management System

This is a school project, built task by task. Read `docs/` before changing anything structural.

## What it is
- **Backoffice:** an authenticated internal web app where the admin manages users and branch users manage their own branch's stock.
- **Client Web:** an anonymous page where people ask questions about products and stock in natural language. An AI agent answers through MCP tools.
- **Product data** (name, price, description and so on) comes ONLY from the external Product API. It is never stored in our DB. The DB stores only `product_sku`.

## Services (monorepo, docker compose)
| Folder | Stack | Status |
|---|---|---|
| `backoffice/` | Python, FastAPI + Jinja2 (SSR), SQLAlchemy 2.0, Alembic, argon2id | DB layer done (Task 1). Web app pending |
| `ai_service/` | Python, FastAPI, `POST /api/ask` (REST), one agent, MCP client (Streamable HTTP) | Pending |
| `product_mcp_server/` | Python MCP SDK (FastMCP). Product tools + read-only stock tools | Pending |
| `client_web/` | Static HTML/JS served by nginx, which proxies `/api` to ai_service | Pending |
| `db` | PostgreSQL 16 | Done |
| `external-products-api` | Provided (github.com/hbtn-edu/hbntory-products-api). Port 5001 on the host, `http://external-products-api:5000` inside compose | Provided |

## Fixed decisions (see docs/00-architecture-and-planning.md)
- Everything is in Python.
- The Backoffice uses SSR, a signed session cookie, and role checks in FastAPI dependencies. The branch always comes from the session user, never from input.
- Client to AI uses REST. AI to MCP uses Streamable HTTP. The AI gets stock data through our own MCP server, connected with a read-only DB role.
- LLM: free tier (Gemini Flash or Groq) through an OpenAI-compatible client. The provider and model are set in `.env`.
- Single agent. It must answer only from tool output and say "unavailable" otherwise.

## Database rules (see docs/01-database-and-backoffice-foundation.md)
- Tables: `branches`, `users`, `stock`. Don't add tables unless a requirement needs one.
- `users`: role is `admin` or `common`. A CHECK requires a branch for common users and forbids one for the admin. A partial unique index allows only one admin. Soft delete uses `deleted_at`, where NULL means active.
- `stock`: UNIQUE(branch_id, product_sku), CHECK(quantity >= 0). Rows that reach 0 are kept.
- All stock changes go through `backoffice/app/services/stock_service.py`. It validates the quantity, the SKU, the branch, and the SKU against the Product API on add (failing closed if the API is down), and locks the row on removal.

## Commands (from backoffice/)
```bash
pip install -r requirements.txt
alembic upgrade head
ADMIN_PASSWORD=... DEMO_USER_PASSWORD=... python -m scripts.seed   # idempotent
pytest -q                                                            # 24 tests, SQLite in memory
```
With Docker, from the root: `cp .env.example .env && docker compose up --build`. The `backoffice-migrate` service runs the migrations and the seed.

## Conventions
- SQLAlchemy 2.0 typed models (`Mapped[...]`). Every schema change is a new Alembic revision, and `alembic check` must stay clean.
- Services flush and the caller commits.
- Never store plain-text passwords. Never commit `.env`.
- Each task gets a doc in `docs/NN-<task>.md`.

## Next
Task 2: the brief is pending, probably the Backoffice web app (auth and routes).
