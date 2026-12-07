# Product MCP Server

MCP server (Python SDK `mcp` 2.x, Streamable HTTP) that gives the AI agent read-only tools over the external Product API (docs/04) and the stock DB (docs/05).

| Tool | Purpose |
| --- | --- |
| `list_products(query?, category?, include_discontinued?, limit?, offset?)` | List or search products (one page of summaries + total) |
| `get_product(sku)` | Full details of one product |
| `list_categories()` | Category names and counts |
| `list_branches()` | Branch codes, names and addresses |
| `get_product_stock(sku)` | Units of one product per branch |
| `get_branch_stock(branch)` | Products in stock in one branch (code, name or city) |
| `find_branches_for_order(items)` | One branch, the smallest split, or shortages for a shopping list |

Errors come back as `isError: true` results whose text starts with `INVALID_ARGUMENT`, `PRODUCT_NOT_FOUND`, `PRODUCT_API_UNAVAILABLE`, `PRODUCT_API_ERROR`, `BRANCH_NOT_FOUND` or `STOCK_DB_UNAVAILABLE`.

## Layout

```
app/server.py        MCPServer, tools, /health, main()
app/product_api.py   async Product API client; every failure -> a coded ProductApiError
app/models.py        tool output structures (become the output schemas)
app/stock_db.py      read-only stock queries (role hbntory_readonly)
app/orders.py        which branch(es) can fill a shopping list (pure logic)
app/config.py        settings from env vars
scripts/try_tools.py manual testing over HTTP (checklist, tool list, single calls)
tests/               pytest, through an in-process MCP client, Product API mocked with respx
```

## Run

With Docker, from the repo root: `docker compose up --build product-mcp-server` serves `http://localhost:8002/mcp`.

Locally:

```bash
python -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt   # Windows
PRODUCT_API_URL=http://localhost:5001 python -m app.server
python -m scripts.try_tools        # manual checklist against the running server
pytest -q                          # 62 tests
```

| Env var | Default | |
| --- | --- | --- |
| `PRODUCT_API_URL` | `http://localhost:5001` | `http://external-products-api:5000` in compose |
| `PRODUCT_API_TIMEOUT_S` | `5` | Product API timeout |
| `STOCK_DATABASE_URL` | (none) | `postgresql://hbntory_readonly:<MCP_DB_PASSWORD>@db:5432/hbntory` in compose; `localhost:5433` from the host |
| `MCP_HOST` / `MCP_PORT` | `127.0.0.1` / `8002` | `0.0.0.0` in compose |
| `MCP_ALLOWED_HOSTS` | `localhost:*,127.0.0.1:*,product-mcp-server:*` | Accepted `Host` headers (DNS rebinding protection) |
