# HBntory: Inventory Management System

HBntory manages the stock of a company's branches and answers public questions about it in plain language.

- **Backoffice** (staff, login required):
  - The **admin** manages users.
  - Each **branch user** manages the stock of their own branch: add, remove, check, list, browse the product catalog.
- **Client Web** (public, no login): anyone can ask things like *"Which branch has the mechanical keyboard?"* or *"I need 3 laptops and 5 mice, where should I go?"*. An AI agent answers **only from live data**, using MCP tools over the provided Product API and the branches' stock.
- **Product data** (names, prices, descriptions) comes **only** from the provided external Product API. It's never stored locally; the database keeps users, branches and stock quantities by product SKU.

## Team

| Member | Role |
| --- | --- |
| Daniel García | Design and implementation of every component, tests, documentation |

## Architecture summary

```mermaid
flowchart LR
    U([Public user]) --> W["Client Web :8080<br/>nginx + HTML/JS"]
    S([Staff]) --> B["Backoffice :8000<br/>FastAPI + Jinja2"]
    W -- "POST /api/ask" --> A["AI Query Service :8001<br/>FastAPI · one agent"]
    A -- "MCP (Streamable HTTP)" --> M["Product MCP Server :8002<br/>7 read-only tools"]
    A -- "chat + tool calls" --> L{{"LLM (Gemini)"}}
    M -- "HTTP" --> P["Product API :5001<br/>(provided)"]
    M -- "SELECT (read-only role)" --> D[("PostgreSQL :5433")]
    B -- "read/write" --> D
    B -- "HTTP" --> P
```

Seven containers run from one `docker-compose.yml`:
- **db**: PostgreSQL 16.
- **external-products-api**: the provided Product API.
- **backoffice-migrate**: a one-shot job that creates the schema, seed data and a read-only DB role.
- **backoffice**, **product-mcp-server**, **ai-service**, **client-web**.

All code is Python except the static page. Full detail is in **[docs/architecture.md](docs/architecture.md)**.

## Setup

**Requirements:** Docker Desktop (or Docker Engine with Compose v2) and a free **Gemini API key** from [aistudio.google.com](https://aistudio.google.com). Any other OpenAI-compatible LLM also works; see the table below.

```bash
git clone <this repo> && cd hbntory
cp .env.example .env
```

Edit `.env`:

| Variable | Set it to |
| --- | --- |
| `POSTGRES_PASSWORD` | Any password for the database |
| `ADMIN_PASSWORD` | The Backoffice admin's password (stored only as an argon2id hash) |
| `DEMO_USER_PASSWORD` | The password of the 3 demo branch users (leave empty to skip creating them) |
| `SESSION_SECRET` | A long random string: `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `MCP_DB_PASSWORD` | Any password for the read-only DB role the AI's stock tools use |
| `LLM_API_KEY` | Your Gemini key (or put it in `GEMINI_API_KEY`) |
| `LLM_BASE_URL`, `LLM_MODEL` | Defaults: Gemini's OpenAI-compatible endpoint and `gemini-3.5-flash-lite`. Groq: `https://api.groq.com/openai/v1`. Local Ollama: `http://host.docker.internal:11434/v1` |

Then:

```bash
docker compose up --build -d
```

The first build takes a few minutes. After that it starts in about 20 s.

| Service | URL |
|---|---|
| **Client Web** (public page) | http://localhost:8080 |
| **Backoffice** | http://localhost:8000 |
| AI Query Service | http://localhost:8001/api/ask (POST `{"question": "..."}`) |
| Product MCP Server | http://localhost:8002/mcp |
| Product API (provided) | http://localhost:5001 |
| PostgreSQL | localhost:5433 |

## How to run each service

Everything at once: `docker compose up --build -d`. Watch the logs with `docker compose logs -f <service>`.

One service (Compose starts what it depends on):

```bash
docker compose up -d external-products-api        # Product API only
docker compose up -d backoffice                   # + db, Product API, migration
docker compose up -d product-mcp-server           # + db, Product API, migration
docker compose up -d client-web                   # + everything the AI needs
```

**Without Docker** (Python 3.12+; run PostgreSQL and the Product API with Compose, or point the URLs elsewhere):

| Service | From its folder |
| --- | --- |
| Backoffice | `pip install -r requirements.txt` · `export DATABASE_URL=postgresql+psycopg://hbntory:<POSTGRES_PASSWORD>@localhost:5433/hbntory` · `alembic upgrade head` · `python -m scripts.seed` · `SESSION_SECRET=… uvicorn app.main:app --port 8000` |
| Product MCP Server | `pip install -r requirements.txt` · `PRODUCT_API_URL=http://localhost:5001 STOCK_DATABASE_URL=postgresql://hbntory_readonly:<MCP_DB_PASSWORD>@localhost:5433/hbntory python -m app.server` |
| AI Query Service | `pip install -r requirements.txt` · `LLM_API_KEY=… MCP_URL=http://localhost:8002/mcp uvicorn app.main:app --port 8001` |
| Client Web | static files in `client_web/public/`; serve them with nginx using `client_web/nginx.conf`, or use Compose |

Each folder's README has its environment variables.

## How to initialize the database

**Automatically.** On every `docker compose up`, the `backoffice-migrate` job:
1. runs `alembic upgrade head` (tables, constraints, indexes),
2. runs `python -m scripts.seed` (idempotent: 3 branches, the admin, 3 demo branch users, 16 sample stock rows whose SKUs are checked against the Product API),
3. runs `python -m scripts.readonly_role` (the read-only role `hbntory_readonly`: `SELECT` on `branches` and `stock` only).

The Backoffice and the MCP server start only after it succeeds. Running it again changes nothing that already exists.

**Manually** (from `backoffice/`, with `DATABASE_URL` pointing at the DB):

```bash
alembic upgrade head
ADMIN_PASSWORD=... DEMO_USER_PASSWORD=... python -m scripts.seed      # --skip-product-check if the API is down
MCP_DB_PASSWORD=... python -m scripts.readonly_role
```

**Start over:** `docker compose down -v && docker compose up --build -d` deletes the DB volume and recreates everything.

## How to access the Backoffice

Open **http://localhost:8000**.

| User | Password | Can |
| --- | --- | --- |
| `admin` | `ADMIN_PASSWORD` from `.env` | **Users** page: list users (and deleted ones), create branch users, change a user's branch or password, soft-delete users. Gets 403 on every stock page |
| `mty_clerk`, `cdmx_clerk`, `gdl_clerk` | `DEMO_USER_PASSWORD` from `.env` | **My branch stock**: add, remove, check a product, list what's in stock. **Product catalog**: search the Product API and add from the list. Only ever their own branch (shown in a banner); 403 on admin pages |

Deleted users can't log in. If a user is deleted or their password changes, their open sessions end on the next click.

## How to use the Client Web Interface

Open **http://localhost:8080**, type a question, and press **Ask** (or click one of the example questions). The answer appears below. It usually takes 10–20 seconds, and the page shows a timer while you wait.

### Example questions

| Kind of question | Example |
|---|---|
| Product details | How much is the Holberton Student Laptop 14? |
| | Tell me about HB-KBD-4101. |
| Product search | Do you sell webcams? |
| What a branch has | What products are available in Guadalajara? |
| | ¿Qué productos hay en la sucursal de Monterrey? *(answers follow the question's language)* |
| Where a product is available | Which branch has the mechanical keyboard? |
| | Which branches have the 27 inch lab monitor, and how many? |
| Shopping list (which branch or branches) | I need 3 student laptops and 5 wireless mice. Which branch should I go to? |
| | I need 15 Holberton Student Laptop 14 and 1 HD webcam. Where can I get them? *(needs two branches)* |
| Branches | Where are your branches? |

What to expect:
- **Not found:** an unknown product or branch is answered as such ("That product does not exist.", "The Cancun branch doesn't exist. Our branches are: …").
- **Unavailable:** if the catalog or stock can't be reached, the answer says *"Product information is unavailable right now."* It never guesses.
- **Out of scope:** opening hours, orders, delivery, small talk and similar questions get one short reply saying what the assistant can help with.
- **No memory:** each question is answered on its own.
- **Debugging:** with `AI_DEBUG=true` in `.env`, answers include a collapsed "How this was answered" list of the tool calls. They're always in `docker compose logs ai-service`.

## Main technical decisions

| Decision | Why | Trade-off |
| --- | --- | --- |
| Everything in **Python** (FastAPI); static JS for the page | One language and toolchain; FastAPI for every backend | No SPA framework (none needed) |
| **Backoffice: server-side rendering** (Jinja2), not REST + JS | Authorization and validation stay in one place on the server; plain forms; no CORS | Full page reloads |
| **Session cookie, not tokens** | Fits SSR forms; `HttpOnly` cookie; deleting a user or changing a password logs them out at once (re-checked per request) | A copied cookie stays valid until it expires (8 h), or until the user is deleted or the password changes |
| **argon2id** passwords | OWASP's first choice: salted, memory-hard, tunable; hashes upgraded at login | About 40 ms per login (on purpose) |
| **Authorization in 3 layers:** route guards, service checks, DB constraints | No rule depends on hiding buttons; the branch always comes from the session | Some checks are repeated |
| **Store only the SKU;** product data always live from the API | Required by the brief; no stale copies | Pages and answers depend on the API (they degrade clearly when it's down) |
| **Our own MCP server** for product **and** stock tools, through a **read-only DB role** | The model never writes SQL; it can't read users or write anything; tool outputs are shaped for the agent | We write and maintain each query |
| **MCP over Streamable HTTP**, stateless | A separate, independently testable service (MCP Inspector works) | One more container and network hop |
| **One agent with a plain tool loop** (no framework) | Easy to read, test and debug; every tool call is logged | No multi-agent specialization |
| **Grounding check** on answers | An invented SKU gets one correction, then a safe fallback | Only SKUs are checked mechanically |
| **OpenAI-compatible LLM client** (Gemini `gemini-3.5-flash-lite`) | Free tier; switch provider or model in `.env` | About 10–20 s per answer on the free tier |
| **REST** between the page and the AI, behind **nginx** | One question, one answer; same origin; rate limit and security headers in one place | No streaming |

The decision records are in [docs/00](docs/00-architecture-and-planning.md), and the reasoning per task in docs/01–06.

## Testing

| | Command | Result |
| --- | --- | --- |
| Backoffice | `cd backoffice && pytest -q` | 103 passed |
| Product MCP Server | `cd product_mcp_server && pytest -q` | 62 passed |
| AI Query Service | `cd ai_service && pytest -q` | 29 passed |
| Client Web | `cd client_web && node --test tests/` | 16 passed |
| **Live integration** (stack running) | `pip install -r integration/requirements.txt && python integration/check_system.py` | 19/19: the complete flow and the 13 critical scenarios |

Unit tests need no running services (SQLite in memory, mocked APIs, a scripted LLM). The integration check uses the real stack, including a real browser and stopping the Product API to check the "unavailable" answer. Evidence: [docs/07](docs/07-integration-and-testing.md) and [docs/test-evidence/](docs/test-evidence/).

## Known limitations

- **AI latency:** 10–20 s per answer on Gemini's free tier, and free-tier quotas apply. There's no streaming, so the page shows a timer instead.
- **The grounding check covers SKUs only.** Quantities and prices rely on the agent's rules and temperature 0; every tested answer was correct, but numbers aren't verified mechanically.
- **Out-of-scope detection** is the model's decision (with a fixed reply), so an unusual question could be misclassified.
- **No conversation memory** in the Client Web (not required).
- **Sessions are signed cookies:** a copied cookie can't be revoked individually before it expires (8 h).
- **No login rate limiting** in the Backoffice. The Client Web's `/api/ask` *is* rate-limited.
- **No stock movement history** (optional in the brief; it would need a new table).
- **Soft-deleted users can't be restored** from the UI. The row is kept, so this would be a small addition.
- **HTTP only** in the compose setup; use HTTPS and `SESSION_HTTPS_ONLY=true` in a real deployment.

## Optional features implemented

- **Shopping-list planning across branches:** one branch if possible; otherwise the *smallest* set of branches, with what to take from each; otherwise the shortages.
- **Product catalog page in the Backoffice:** search, category filter, paging, this branch's quantity per product, and add straight from the list.
- **Rate limiting** on the public AI endpoint (nginx, 10 per minute per IP) to protect the LLM quota.
- **Debug mode for the agent** (`AI_DEBUG`): the tool-call trace in responses and on the page; always logged with a request id.
- **Grounding check** and **coded tool errors** with instructions, so the agent says "unavailable" or "doesn't exist" instead of guessing.
- **Security extras:**
  - CSRF tokens,
  - password-change and deletion logging users out immediately,
  - argon2 hash upgrades,
  - a read-only DB role for the AI,
  - a CSP and same-origin proxy on the public page,
  - Host-header protection on the MCP endpoint,
  - authorization tests generated from the route list.
- **Graceful degradation:** pages and answers work with partial data when the Product API is down, and say so.
- **Multilingual answers:** the assistant replies in the question's language.
- **Dark mode and phone layout** on both web interfaces.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| Windows: `failed to evaluate path "https://github.com/..."` when building | Keep `COMPOSE_BAKE=false` in `.env` (already in `.env.example`) |
| Port 5432 already in use (a local PostgreSQL) | The DB is published on **5433** by default (`POSTGRES_HOST_PORT`) |
| The AI page says the assistant is unavailable | Check `LLM_API_KEY` and `LLM_MODEL`: `docker compose logs ai-service` shows the provider's error (e.g. a retired model → HTTP 404) |
| AI answers are slow | Normal on the free tier. Try `LLM_REASONING_EFFORT=none` or another model |
| "You're asking too quickly" | The public page's rate limit (10 per minute). Wait a few seconds |

## Documentation

- [Architecture (as built)](docs/architecture.md)
- [Task 0: Architecture & Planning](docs/00-architecture-and-planning.md)
- [Task 1: Database Design & Backoffice Foundation](docs/01-database-and-backoffice-foundation.md)
- [Task 2: Backoffice Authentication & Authorization](docs/02-backoffice-authentication-and-authorization.md)
- [Task 3: Backoffice Functionalities](docs/03-backoffice-functionalities.md)
- [Task 4: Product MCP Server](docs/04-product-mcp-server.md)
- [Task 5: AI Query Service](docs/05-ai-query-service.md)
- [Task 6: Client Web Interface](docs/06-client-web-interface.md)
- [Task 7: Integration and Testing](docs/07-integration-and-testing.md) · [Test evidence](docs/test-evidence/)
- [Final presentation](docs/08-final-presentation.md): run sheet and live-demo script · [Q&A preparation](docs/09-qa-preparation.md)

## Repository structure

```
backoffice/            FastAPI + Jinja2 + SQLAlchemy + Alembic: auth, users, stock, catalog
product_mcp_server/    MCP server: product tools (Product API) + read-only stock tools (DB)
ai_service/            AI Query Service: POST /api/ask, one agent over the MCP tools
client_web/            public page (static HTML/JS) + nginx config
integration/           live end-to-end check of the whole stack
docs/                  architecture, one doc per task, test evidence, screenshots
docker-compose.yml     all services + the provided Product API
.env.example           every setting, with comments
```
