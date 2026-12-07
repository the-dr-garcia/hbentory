# Task 0 — Architecture & Planning

Dec 7, 2026 · @Daniel Garcia

## Summary

- **6 services** in one monorepo, run with `docker compose`: Client Web, AI Query Service, Product MCP Server, Backoffice, PostgreSQL, and the provided Product API.
- **Everything is in Python**: FastAPI for every backend, SQLAlchemy 2.0 + Alembic for the database, and the official MCP Python SDK.
- **Product data is never stored.** The DB keeps only users, branches and stock rows keyed by the product **SKU**.
- **Communication decisions:** Backoffice uses **server-side rendering** (Jinja2) · Client ↔ AI uses **REST** · AI ↔ MCP uses **MCP over Streamable HTTP**.
- **Stock access for the AI** goes through **our own MCP server** as read-only, purpose-built tools, not a generic SQL tool.
- **The MVP** covers every mandatory requirement. Streaming, audit logs, caching and multi-agent setups are left for later.

---

## 1. System Architecture

### 1.1 Service diagram

```mermaid
flowchart LR
    user([Anonymous user]) --> client
    staff([Admin / Branch user]) --> bo

    subgraph public[Public side]
        client[Client Web<br/>static HTML/JS · nginx]
        ai[AI Query Service<br/>FastAPI · LLM agent]
    end

    subgraph tools[Tool layer]
        mcp[Product MCP Server<br/>FastMCP · Streamable HTTP]
    end

    subgraph internal[Internal side]
        bo[Backoffice<br/>FastAPI · Jinja2 · SQLAlchemy]
    end

    db[(PostgreSQL<br/>users · branches · stock)]
    api[Product API<br/>provided · read-only]
    llm{{LLM provider<br/>free tier}}

    client -- "REST: POST /api/ask" --> ai
    ai -- "chat + tool calls (HTTPS)" --> llm
    ai -- "MCP tools (Streamable HTTP)" --> mcp
    mcp -- "HTTP GET /api/v1/products…" --> api
    mcp -- "read-only SQL (stock queries)" --> db
    bo -- "SQLAlchemy (read/write)" --> db
    bo -- "HTTP GET product details" --> api
```

### 1.2 Services and responsibilities

| Service | Tech | Responsibility | Port (host) |
| --- | --- | --- | --- |
| **Client Web** (`client_web/`) | Static HTML + vanilla JS, served by nginx | A single search box. Sends one question and shows one answer. No login and no history. nginx also proxies `/api/*` to the AI service, so CORS isn't needed. | 8080 |
| **AI Query Service** (`ai_service/`) | FastAPI, MCP client, OpenAI-compatible LLM client | Receives a question, runs one agent with MCP tools, and returns a grounded answer. Never touches the DB or the Product API directly. | 8001 |
| **Product MCP Server** (`product_mcp_server/`) | Python MCP SDK (FastMCP) | Bridges the AI to the Product API (list, search and details) and exposes **read-only stock tools** over the DB. | 8002 |
| **Backoffice** (`backoffice/`) | FastAPI + Jinja2 + SQLAlchemy 2.0 + Alembic | Login, user management for the admin, and stock operations for branch users. The only service that **writes** to the DB. | 8000 |
| **PostgreSQL** | postgres:16 | Stores local data: users, branches and stock. | 5432 |
| **Product API** (provided) | Docker container from `hbtn-edu/hbntory-products-api` | Read-only product catalog. Reached at `http://external-products-api:5000` inside the compose network. | 5001 |

### 1.3 How services communicate

| From → To | Protocol | Purpose |
| --- | --- | --- |
| Browser → Client Web | HTTP | Loads the static page |
| Client Web → AI Query Service | REST, `POST /api/ask` (JSON) | Sends one question and gets one answer |
| AI Query Service → LLM | HTTPS (OpenAI-compatible API) | Model reasoning and tool-call decisions |
| AI Query Service → MCP Server | MCP over Streamable HTTP | Lists and calls tools |
| MCP Server → Product API | HTTP GET | Product list, search and details |
| MCP Server → PostgreSQL | SQL through a **read-only DB role** | Stock queries |
| Browser → Backoffice | HTTP, server-rendered HTML forms | Internal UI |
| Backoffice → PostgreSQL | SQLAlchemy through the read/write role | Users and stock CRUD |
| Backoffice → Product API | HTTP GET (httpx) | Validates SKUs and shows product names and details next to stock |

All services share one Docker network. Only the Client Web and Backoffice ports need to be opened to users.

### 1.4 Data stored locally (PostgreSQL)

**`branches`**: `id`, `code` (unique, e.g. `MTY-01`), `name`, `address`. Branch data is local company data, so storing it is allowed. Branches are **seeded**.

**`users`**

- `id`, `username` (unique), `password_hash` (argon2id), `role` (`admin` | `common`)
- `branch_id` (FK → branches, nullable)
- `is_deleted` / `deleted_at` for soft delete, plus `created_at` and `updated_at`
- A CHECK constraint requires a branch for `common` users and forbids one for `admin`.
- One `admin` user is seeded. There is no way to create another admin.

**`stock`**

- `id`, `branch_id` (FK), `product_sku` (string), `quantity` (int), `updated_at`
- `UNIQUE(branch_id, product_sku)` gives one row per product per branch.
- `CHECK (quantity >= 0)` guarantees on the DB side that stock never goes negative.

**Product identifier:** we store the **SKU** (e.g. `HB-LAP-1001`), not the numeric id. The API accepts either in `/api/v1/products/{id_or_sku}`, and the SKU is stable, readable, and something a user may type into a question.

### 1.5 Data that comes from the Product API (never stored)

This covers name, description, category, brand, supplier, unit price, currency, discontinued flag, weight, tags and `updated_at`. Every screen or answer that needs these fields fetches them live from `/api/v1/products…`.

### 1.6 How the AI agent gets product and stock information

The agent has **no direct access** to the DB or the Product API. It can only call these MCP tools:

| Tool | Source | Description |
| --- | --- | --- |
| `list_products(q?, category?, limit?, offset?)` | Product API | Lists or filters the catalog |
| `search_products(q)` | Product API | Finds products by name, SKU, description or tag |
| `get_product(id_or_sku)` | Product API | Full details for one product |
| `list_branches()` | DB (read-only) | Branch codes and names |
| `get_stock_for_product(sku)` | DB (read-only) | Quantity per branch for one SKU |
| `get_branch_stock(branch)` | DB (read-only) | SKUs and quantities in one branch |
| `find_branches_for_order(items: [{sku, qty}])` | DB (read-only) | Branches that can fill the whole order, or the best split if none can |

**Example flow** for *"Which branch has stock of the Ergo keyboard?"*:

1. The client sends `POST /api/ask`.
2. The agent calls `search_products("Ergo keyboard")` and gets the SKU.
3. It calls `get_stock_for_product(sku)` and gets the quantity per branch.
4. It writes the answer using only that tool output.

**Grounding rules for the agent**

- The system prompt says to answer **only from tool results** and to reply *"That information isn't available"* when the tools return nothing.
- Temperature is 0 and the tool loop stops after a fixed number of steps.
- If a tool fails (Product API down or a 404), the agent reports that the information is unavailable and doesn't guess.

### 1.7 Security and authorization (Backoffice)

- **Password hashing:** argon2id through `argon2-cffi`. It's the current OWASP recommendation: memory-hard, salted, and slow to brute-force.
- **Authentication:** a login form checks the hash. If it matches, a signed session cookie (`HttpOnly`, `SameSite=Lax`) stores the user id. Soft-deleted users **can't log in**.
- **Authorization** is enforced in FastAPI dependencies on every route:
  - `require_admin` guards user management.
  - `require_common` guards stock routes.
  - The branch always comes from the **session user, never from form input**, so a common user can't reach another branch even with a crafted request.
  - The admin gets 403 on every stock route.
- **Stock rules:** quantity must be a positive integer. A removal that would push stock below zero is rejected in the service layer, and the DB CHECK constraint is the final safeguard.

### 1.8 Repository structure

```
project-root/
  backoffice/            # FastAPI + Jinja2 + SQLAlchemy + Alembic
  ai_service/            # FastAPI + agent + MCP client
  product_mcp_server/    # FastMCP server (product + stock tools)
  client_web/            # index.html, app.js, nginx.conf
  docs/                  # this document, diagrams, decision records
  docker-compose.yml     # all services + provided Product API
  .env.example           # DB creds, LLM key/provider/model, secrets
  README.md
```

---

## 2. Communication Strategy Decision Record

### D1 — Backoffice: Server-Side Rendering (FastAPI + Jinja2)

- **Selected:** SSR with HTML forms. No separate REST API and no JS frontend.
- **Main benefit:**
  - One codebase and one deployment.
  - Session-cookie auth is simple.
  - Authorization lives in the route handlers, right next to the data.
  - No CORS or token handling.
- **Trade-off:**
  - Full page reloads make for a less dynamic UX.
  - We have to think about CSRF (mitigated with `SameSite=Lax` cookies and POST-only mutations).
  - The UI logic can't be reused by other clients.

### D2 — Client Web ↔ AI Query Service: REST

- **Selected:** `POST /api/ask` with `{ "question": "…" }`, which returns `{ "answer": "…" }`.
- **Main benefit:**
  - Every question is independent and stateless, so request/response fits exactly.
  - It's easy to test with curl or pytest.
  - There's no connection state to manage.
- **Trade-off:**
  - No streaming, so the user waits for the full answer (several seconds when several tool calls run). We'll show a loading indicator and set timeouts.
  - Streaming (SSE or WebSocket) is listed as optional.

### D3 — AI Query Service ↔ MCP tools: MCP over Streamable HTTP

- **Selected:** the MCP server runs as its own container. The AI service connects with the MCP Python SDK client over Streamable HTTP and passes the discovered tool schemas to the LLM.
- **Main benefit:**
  - Real service separation, as the project asks.
  - The server can be tested on its own (for example with MCP Inspector).
  - Other MCP clients could reuse it.
- **Trade-off:**
  - One more container and network hop than the stdio transport.
  - We must handle the MCP server being unreachable.

### D4 — Stock access for the AI: extend our own MCP server

- **Selected:** add read-only stock tools to our MCP server, instead of using MCP Toolbox for Databases.
- **Main benefit:**
  - Controlled queries only. The LLM can't run arbitrary SQL.
  - It connects as a **read-only DB role**.
  - Tool outputs are shaped for the agent, for example `find_branches_for_order`.
  - Everything stays in Python and in one tool server.
- **Trade-off:**
  - We write and maintain each query ourselves.
  - A question the tools don't cover can't be answered (which is acceptable, since the agent must then say the information is unavailable).

### Related choices

| Choice | Selected | Why |
| --- | --- | --- |
| Backoffice → Product API | Direct HTTP with httpx (not through MCP) | MCP exists for the AI, and the Backoffice only needs simple GETs |
| Database | PostgreSQL 16 | Robust CHECK/UNIQUE constraints, and it works well with SQLAlchemy and Alembic |
| LLM | Free tier (Gemini Flash or Groq) behind an OpenAI-compatible client | Switching provider or model only means editing `.env` |
| Agent design | One agent with tools | The questions are simple lookups, so one agent keeps things reliable and debuggable |

---

## 3. Minimum Viable Product

### 3.1 Implement first (MVP: every mandatory requirement)

1. **Infrastructure:**
   - `docker-compose.yml` with all 6 services, a `.env.example`, and the Product API running.
2. **Database:**
   - SQLAlchemy models for branches, users and stock, plus an Alembic migration.
   - Constraints: CHECK on quantity, UNIQUE on branch + SKU, and the role/branch rule.
   - Seeds: branches and the `admin` user.
3. **Backoffice auth:**
   - Login and logout, argon2id hashing, a session cookie, and role dependencies.
   - Soft-deleted users are blocked.
4. **Admin features:**
   - List, create, modify and soft-delete users.
   - Change a user's password and branch.
5. **Common user features:**
   - Add, remove and consult stock.
   - List the products in stock for their branch, with names from the Product API.
   - Quantity is validated, and SKUs are checked against the Product API.
6. **MCP server:**
   - The product tools: `list_products`, `search_products` and `get_product`.
   - The stock tools: `list_branches`, `get_stock_for_product`, `get_branch_stock` and `find_branches_for_order`.
7. **AI Query Service:**
   - `POST /api/ask` runs one agent with the MCP tools and the grounding rules.
8. **Client Web:**
   - One page with a search box, a loading state and the answer area.
9. **Docs:**
   - The README covers how to run the system, the credentials, and links to this document.

**Build order:** a walking skeleton first, meaning every container starts and the services can talk to each other end to end. Then we add features service by service: DB → Backoffice → MCP → AI → Client.

### 3.2 Leave for later (after the MVP works end to end)

- Automated tests (pytest), especially for authorization rules, negative-stock protection and the MCP tools.
- Friendlier validation and error messages in the Backoffice.
- Graceful handling when the Product API is slow or down (timeouts and retries, using the API's `simulate_delay_ms` and `force_error` to test).
- Structured logging across services.

### 3.3 Optional (only if time allows)

- Streaming answers (SSE or WebSocket) in the Client Web.
- A stock movement history or audit log table.
- In-memory caching of Product API responses (never persisted).
- Pagination and product search in the Backoffice UI.
- A multi-agent design (router plus specialists).
- Conversation history in the client.
- GitHub Actions CI (lint + tests).
- Rate limiting on `/api/ask` to protect the free LLM quota.

### 3.4 Main risks

| Risk | Mitigation |
| --- | --- |
| Free LLM rate limits or unreliable tool calling | The provider is set in `.env`, there's a fallback provider, temperature is 0, and the tool set is small and well described |
| Late integration problems | Build the walking skeleton in the first iteration, and keep the compose file working from day one |
| Product API unavailable | Timeouts, plus clear "unavailable" messages in both the Backoffice and the agent |
