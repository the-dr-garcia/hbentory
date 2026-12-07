# HBntory: Inventory Management System

This is a school project, built task by task. Read `docs/` before changing anything structural.

## What it is
- **Backoffice:** an authenticated internal web app where the admin manages users and branch users manage their own branch's stock.
- **Client Web:** an anonymous page where people ask questions about products and stock in natural language. An AI agent answers through MCP tools.
- **Product data** (name, price, description and so on) comes ONLY from the external Product API. It is never stored in our DB. The DB stores only `product_sku`.

## Services (monorepo, docker compose)
| Folder | Stack | Status |
|---|---|---|
| `backoffice/` | Python, FastAPI + Jinja2 (SSR), SQLAlchemy 2.0, Alembic, argon2id | Done: DB layer (Task 1), auth (Task 2), features (Task 3). Runs on :8000 |
| `ai_service/` | Python, FastAPI, `POST /api/ask` (REST) on :8001, one agent, `mcp.Client` + OpenAI-compatible LLM (Gemini `gemini-3.5-flash-lite`) | Done (Task 5) |
| `product_mcp_server/` | Python MCP SDK **2.x** (`MCPServer`, not 1.x `FastMCP`), Streamable HTTP on :8002 `/mcp` | Product tools (Task 4) and read-only stock tools (Task 5) done |
| `client_web/` | Static HTML/JS (no build step) served by nginx on :8080, which proxies `/api/ask` and `/api/question-types` to ai-service | Done (Task 6) |
| `db` | PostgreSQL 16, host port **5433** (5432 is taken by a native PostgreSQL 18 on this machine) | Done |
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

## Backoffice (see docs/02-backoffice-authentication-and-authorization.md and docs/03-backoffice-functionalities.md)
- `app/main.py` (app factory, session middleware), `app/deps.py` (DB session, current user, `require_admin` / `require_common`, CSRF), `app/routes/{auth,admin,stock}.py`, `app/services/user_service.py`.
- Every router declares its role guard and `verify_csrf`. Every POST form must include `<input type="hidden" name="csrf_token" value="{{ csrf_token(request) }}">`.
- The session is re-checked on every request: soft-deleted users and users whose password changed are logged out. Old argon2 hashes are re-hashed at login.
- Authorization has two backend layers: router guards (`require_admin` / `require_common`), plus service checks (`stock_service.branch_of`, `user_service._require_admin(actor)`). Keep both when adding routes. New routes go under `/admin` or `/stock`, or `test_every_route_is_classified` fails.
- Routes commit after a service call succeeds and roll back on `StockError` / `UserError`. They use Post/Redirect/Get with `flash()`.
- Product names are fetched live (`ProductClient.get_catalog`, `search_products`, `get_categories`). If the Product API is down, pages still render; adding stock fails closed. `/stock/products` is the catalog page.
- Stock pages include `stock/_branch.html` (the "You are operating on" banner), and stock messages name the branch code. `return_to` redirects are limited to `/stock` pages.
- `ProductClient.product_exists` requires an exact SKU match (the API also resolves numeric ids).

## Product MCP server (see docs/04-product-mcp-server.md)
- Tools: `list_products`, `get_product` (SKU only, never numeric ids), `list_categories`. Outputs are pydantic models in `app/models.py`, which become the output schemas.
- Every Product API failure must become a coded `ToolError` (`INVALID_ARGUMENT` / `PRODUCT_NOT_FOUND` / `PRODUCT_API_UNAVAILABLE` / `PRODUCT_API_ERROR`). Any other exception reaches the agent as the SDK's generic "Error executing tool".
- Stateless Streamable HTTP with JSON responses. `MCP_ALLOWED_HOSTS` is the Host allowlist (other hosts get 421).
- Stock tools (`list_branches`, `get_product_stock`, `get_branch_stock`, `find_branches_for_order`) use fixed SQL in `app/stock_db.py`, run as the role `hbntory_readonly` (SELECT on branches and stock only; created by `backoffice/scripts/readonly_role.py` in backoffice-migrate). The order logic is in `app/orders.py` (pure). Errors: `BRANCH_NOT_FOUND`, `STOCK_DB_UNAVAILABLE`.
- psycopg's async mode needs the Selector event loop on Windows (`main()` sets it; tests use a fake DB).
- Tests: `pytest -q` in `product_mcp_server/` (62 tests, in-process `mcp.Client` + respx + a fake DB). Manual tests: `python -m scripts.try_tools` against the running server.

## AI Query Service (see docs/05-ai-query-service.md)
- `app/agent.py` is a plain tool loop (8 turns / 12 tool calls max) with a grounding check: SKUs in an answer must appear in the question or in tool output. `app/prompts.py` holds the question types and rules.
- Tools are discovered from MCP at request time; `toolbox.openai_schema` inlines `$ref`s for provider compatibility. Assistant messages are appended raw (Gemini 3 thought signatures).
- LLM settings in `.env`: `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` (else compose falls back to `GEMINI_API_KEY` in `.env`), `LLM_REASONING_EFFORT`, `AI_DEBUG`. `gemini-2.5-flash` returns 404 for this key; `gemini-3.5-flash` is slow (40-90 s); `flash-lite` takes 9-19 s per question.
- Only `ai-service` receives the LLM key. The backoffice services get explicit env vars, not `env_file: .env`.
- Tests: `pytest -q` in `ai_service/` (29, scripted model + fake toolbox). Live check: POST questions to :8001 with `AI_DEBUG=true`.

## Commands (from backoffice/)
```bash
python -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt   # Windows
alembic upgrade head
ADMIN_PASSWORD=... DEMO_USER_PASSWORD=... python -m scripts.seed   # idempotent
SESSION_SECRET=... uvicorn app.main:app --reload                     # http://localhost:8000
pytest -q                                                            # 103 tests, SQLite in memory
```
With Docker, from the root: `cp .env.example .env && docker compose up --build`. The `backoffice-migrate` service runs the migrations and the seed, then `backoffice` serves http://localhost:8000. On Windows, `COMPOSE_BAKE=false` (already in `.env.example`) is needed to build the Product API from its git URL.

## Conventions
- SQLAlchemy 2.0 typed models (`Mapped[...]`). Every schema change is a new Alembic revision, and `alembic check` must stay clean.
- Services flush and the caller commits.
- Never store plain-text passwords. Never commit `.env`.
- Each task gets a doc in `docs/NN-<task>.md`.

## Client Web (see docs/06-client-web-interface.md)
- `public/api.js` maps every HTTP outcome to a user message; `public/render.js` escapes before formatting (keep it that way: the answer is put in with innerHTML). The CSP forbids inline scripts and styles, so keep JS and CSS in files.
- Sections are toggled with the `hidden` attribute; `[hidden] { display: none !important; }` must stay (a class's `display` broke it once).
- nginx: `limit_req` 10/min per IP on /api/ask, `proxy_connect_timeout 5s` (a stopped container otherwise hangs 60 s), a variable upstream with the Docker resolver so nginx starts without ai-service.
- Tests: `node --test tests/` in `client_web/` (16). UX checks were done with Playwright driving the installed Chrome (scratchpad venv, not part of the repo).

## Next
Tasks 0-7 are done: the whole system runs with `docker compose up --build`.
- Task 7: `integration/check_system.py` is the live end-to-end check (19 checks, 13 critical scenarios). It writes `docs/test-evidence/integration-report.md`. Use `--project <name>` for a fresh compose project and `--no-outage` to keep the Product API up. `docs/architecture.md` is the as-built architecture, docs/07 maps scenarios to tests, and docs/08 has the 10-minute run sheet and the 4-minute demo script, and docs/09 the Q&A bank (Task 8). The deck is a claude.ai Slides artifact: https://claude.ai/artifact/SHaka5aWrtMHSvMUBBd1xW. The recorded demo is in `docs/demo/`.
- Before checks that change data, keep the stock net-zero, and remember that created users can only be soft-deleted (usernames stay taken).
The user works task by task from pasted briefs. Map each brief item to code, tests and a `docs/NN` section.
