# HBntory — Architecture (as built)

This describes the system as delivered. The original plan is in [docs/00](00-architecture-and-planning.md); §6 lists where the build differs from it and why.

## 1. Services

```mermaid
flowchart LR
    public([Anyone]) -- ":8080" --> web
    staff([Admin / branch user]) -- ":8000" --> bo

    subgraph public_side[Public side]
        web["Client Web<br/>nginx + static HTML/JS"]
        ai["AI Query Service<br/>FastAPI · one agent"]
    end
    subgraph tools[Tool layer]
        mcp["Product MCP Server<br/>MCP SDK 2.x · Streamable HTTP"]
    end
    subgraph internal[Internal side]
        bo["Backoffice<br/>FastAPI · Jinja2 · SQLAlchemy"]
        mig["backoffice-migrate<br/>(one-shot: Alembic, seed, read-only role)"]
    end

    db[("PostgreSQL 16<br/>branches · users · stock")]
    api["Product API<br/>(provided)"]
    llm{{"LLM<br/>Gemini, OpenAI-compatible"}}

    web -- "POST /api/ask (REST, proxied, rate-limited)" --> ai
    ai -- "chat + tool calls" --> llm
    ai -- "MCP over Streamable HTTP" --> mcp
    mcp -- "HTTP GET" --> api
    mcp -- "SELECT as hbntory_readonly" --> db
    bo -- "read/write (SQLAlchemy)" --> db
    bo -- "HTTP GET" --> api
    mig -- "DDL, seed, roles" --> db
```

| Service (compose name) | Folder | Port (host) | Stack | Responsibility |
| --- | --- | --- | --- | --- |
| `client-web` | `client_web/` | **8080** | nginx 1.27, vanilla JS (ES modules) | Public question page. Proxies `/api/ask` and `/api/question-types` only; rate limit and security headers |
| `ai-service` | `ai_service/` | 8001 | FastAPI, `mcp.Client`, `openai` SDK (OpenAI-compatible) | `POST /api/ask`: one agent, tool loop over MCP, grounding check, logs every tool call |
| `product-mcp-server` | `product_mcp_server/` | 8002 (`/mcp`) | MCP Python SDK 2.3 (`MCPServer`), httpx, psycopg 3 | 7 read-only tools: 3 over the Product API, 4 over the stock DB |
| `backoffice` | `backoffice/` | **8000** | FastAPI + Jinja2 (SSR), SQLAlchemy 2.0, argon2-cffi | Login, user management (admin), stock operations (branch users), product catalog view |
| `backoffice-migrate` | `backoffice/` | — | Alembic, seed scripts | Runs once per start: `alembic upgrade head`, the idempotent seed, the read-only role. Other services wait for it to succeed |
| `db` | — | 5433 | PostgreSQL 16 | The only local data store |
| `external-products-api` | (built from GitHub) | 5001 | Provided | Read-only product catalog |

Only the Backoffice writes to the database. Only the MCP server talks to the Product API on the AI's behalf. Only the AI service talks to the LLM.

## 2. Data

```mermaid
erDiagram
    BRANCHES ||--o{ USERS : "employs (branch users only)"
    BRANCHES ||--o{ STOCK : holds
    BRANCHES { int id PK
               varchar code UK
               varchar name
               varchar address }
    USERS { int id PK
            varchar username UK
            varchar password_hash "argon2id"
            varchar role "admin | common"
            int branch_id FK "NULL for admin"
            timestamptz deleted_at "NULL = active" }
    STOCK { int id PK
            int branch_id FK
            varchar product_sku "external id"
            int quantity "CHECK >= 0" }
```

- **Product data is never stored.** Stock rows hold the SKU only; names, prices and descriptions are fetched live from the Product API.
- **Rules are enforced in the DB as well as in code:**
  - a CHECK ties role and branch,
  - a partial unique index allows only one admin,
  - `UNIQUE(branch_id, product_sku)`,
  - `CHECK(quantity >= 0)`,
  - foreign keys use `RESTRICT`.
- **Two DB roles:**
  - the owner (used by the Backoffice and migrations), and
  - `hbntory_readonly` (the MCP server): `SELECT` on `branches` and `stock` only, read-only transactions, no access to `users`.

## 3. Key flows

### 3.1 A branch user adds stock

1. Browser `POST /stock/add` with the SKU, the quantity and a CSRF token (session cookie).
2. `verify_csrf`, then `require_common`: a branch user with an active session; a deleted user or a changed password ends the session.
3. `stock_service.add_stock(user, …)`:
   - The branch comes from `branch_of(user)`; any branch in the form is ignored.
   - The quantity must be a positive integer, and the SKU well formed.
   - `GET /api/v1/products/{sku}` on the Product API must match the SKU exactly. If the API is down, the add is refused (fails closed).
   - The row is locked `FOR UPDATE`, the quantity incremented, and the change flushed.
4. The route commits, sets a flash message naming the branch, and redirects (Post/Redirect/Get).

### 3.2 A public question

1. Browser `POST /api/ask` on `:8080`. nginx checks the rate limit and proxies to `ai-service:8001`.
2. The AI service opens an MCP session and discovers the 7 tools.
3. Loop (at most 8 model turns and 12 tool calls): the model gets the rules, the question and the results so far, and asks for tools. The service calls them over MCP and logs each one.
4. MCP tools:
   - Product tools call the Product API.
   - Stock tools run fixed, parameterized SQL as `hbntory_readonly`.
   - Every failure comes back as a coded error (`*_NOT_FOUND`, `*_UNAVAILABLE`, …).
5. The final answer passes the grounding check: every SKU in it must have come from the question or from tool output.
6. `{"answer", "request_id"}` → the page renders it (escaped, light Markdown).

## 4. Security boundaries

| Boundary | Mechanism |
| --- | --- |
| Backoffice authentication | argon2id (64 MiB, t=3, p=4, random salt), with hashes upgraded at login; a signed `HttpOnly`, `SameSite=Lax` session cookie, re-checked against the DB on every request; one generic login error with equal timing |
| Backoffice authorization | Router-level role guards, plus service-level checks (`branch_of`, `_require_admin`), plus DB constraints. Tests are generated from the route list so no route goes unguarded |
| CSRF | A per-session token on every POST form, plus `SameSite=Lax` |
| AI → data | No SQL from the model; fixed tools only; the read-only role; no internal ids in tool output |
| AI → user | The grounding check; coded errors with instructions; the rules forbid exposing internals; out-of-scope replies |
| Public page | Answers escaped before formatting; a CSP with no inline scripts and no framing; only 2 API routes proxied; 10 requests per minute per IP |
| MCP endpoint | A Host-header allowlist (DNS-rebinding protection) → 421 for other hosts |
| Secrets | `.env` only (gitignored). Each container gets just the variables it needs; only `ai-service` gets the LLM key |

## 5. Configuration

Everything comes from environment variables (`.env`, see `.env.example`): the DB credentials, the admin and demo passwords (stored only as hashes), `SESSION_SECRET`, `MCP_DB_PASSWORD` (the read-only role), `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY` (or `GEMINI_API_KEY`), `LLM_REASONING_EFFORT`, `AI_DEBUG`, `POSTGRES_HOST_PORT`, and `COMPOSE_BAKE=false` (needed on Windows).

## 6. Differences from the plan (docs/00)

| Plan | As built | Why |
| --- | --- | --- |
| `users.is_deleted` / `deleted_at` | `deleted_at` only | One column says both whether and when (docs/01) |
| Stock tools named `get_stock_for_product` and friends | `get_product_stock`, `get_branch_stock`, `find_branches_for_order`, `list_branches` (+ `list_categories`) | Names chosen when the tools were built; `list_categories` makes the category filter usable |
| `search_products` as a separate tool | Merged into `list_products(query=…)` | One listing tool with filters and paging is simpler for the model |
| Gemini Flash (2.5) | `gemini-3.5-flash-lite` | 2.5 Flash returns 404 for new keys; 3.5 Flash took 40–90 s per answer; Flash-Lite takes 9–19 s with correct tool use (measured, docs/05) |
| PostgreSQL on host port 5432 | 5433 (configurable) | A native PostgreSQL 18 on the dev machine already used 5432 |
| A Backoffice product page (optional) | `/stock/products`: a searchable catalog with branch quantities | It helps users see which product they're working with (Task 3 brief) |
| Rate limiting (optional) | nginx, 10 per minute per IP | Protects the free LLM quota |
| MCP SDK "FastMCP" | MCP SDK 2.x `MCPServer` | The current SDK version renamed the class |
