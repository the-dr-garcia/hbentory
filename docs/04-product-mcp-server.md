# Task 4 — Product MCP Server

Dec 7, 2026 · @Daniel Garcia

## Summary

- **`product_mcp_server/`**: an MCP server built with the official Python SDK (**mcp 2.3**, `MCPServer`). It's served over **Streamable HTTP** at `http://localhost:8002/mcp` (`http://product-mcp-server:8002/mcp` inside compose), as decided in D3 (docs/00).
- **3 read-only tools:**
  - `list_products`: list or search, with category and paging.
  - `get_product`: details by SKU.
  - `list_categories`: valid values for `list_products`' category filter.
  Each has typed inputs with limits, and a typed **output schema**.
- **Only what the agent needs is exposed.** Products are identified by SKU only (no numeric ids). Sorting, suppliers, and the API's test switches (`simulate_delay_ms`, `force_error`) aren't exposed. Results are capped at 25 per page.
- **Errors are never silent.** Every failure reaches the agent as an MCP error result (`isError: true`) whose message starts with a stable code: `INVALID_ARGUMENT`, `PRODUCT_NOT_FOUND`, `PRODUCT_API_UNAVAILABLE` or `PRODUCT_API_ERROR`. The message also says what to do next.
- **Tested manually** over real HTTP with a checklist script and the official **MCP Inspector**, including stopping the Product API mid-run. Plus **34 automated tests** that go through a real MCP client session.

---

## 1. Design

```mermaid
flowchart LR
    ai[AI Query Service<br/>MCP client] -- "MCP over Streamable HTTP<br/>POST /mcp (JSON-RPC)" --> mcp[Product MCP Server<br/>:8002]
    mcp -- "HTTP GET, 5 s timeout" --> api[Product API<br/>provided]
    insp[MCP Inspector /<br/>scripts/try_tools.py] -. manual tests .-> mcp
```

| Choice | Why |
| --- | --- |
| Official SDK, `MCPServer` (mcp 2.3) | Tool schemas come from type hints and pydantic models. Errors follow the protocol (`isError` results). The same package provides the client the AI service will use |
| Streamable HTTP, **stateless**, JSON responses | Each tool call is one independent request/response: no server push, no session to keep. It's simple to proxy, restart and scale |
| Own container, port 8002 | Real separation between services (D3). It can be tested alone (Inspector, curl) |
| Host header allowlist | The SDK only turns DNS-rebinding protection on by itself when bound to localhost. In Docker we bind `0.0.0.0`, so `MCP_ALLOWED_HOSTS` (default `localhost:*,127.0.0.1:*,product-mcp-server:*`) is set explicitly. Any other Host gets **421** |
| No DB access (yet) | This task covers the Product API only. The read-only **stock** tools planned in docs/00 §1.6 will be added to this same server when a task asks for them |

Code: `app/server.py` (tools, server setup), `app/product_api.py` (HTTP client and error mapping), `app/models.py` (output structures), `app/config.py` (env settings).

---

## 2. Tool definitions

All three are marked `readOnlyHint: true`, `idempotentHint: true` and `openWorldHint: true` (they read an external system).

### `list_products` — List or search products

| Input | Type | Default | Rules |
| --- | --- | --- | --- |
| `query` | string | `""` | ≤ 100 chars. Matched against name, SKU, description and tags |
| `category` | string | `""` | ≤ 100 chars. Exact category name (case-insensitive), see `list_categories` |
| `include_discontinued` | boolean | `false` | |
| `limit` | integer | `10` | 1–25 |
| `offset` | integer | `0` | ≥ 0 |

Output (`ProductList`):
```json
{ "total": 2, "offset": 0, "limit": 10, "has_more": false, "next_offset": null,
  "products": [ { "sku": "HB-KBD-4102", "name": "Compact Keyboard ES", "category": "Accessories",
                  "brand": "Campus", "unit_price": 49.99, "currency": "USD", "discontinued": false } ] }
```
`has_more` and `next_offset` tell the agent how to fetch the next page without doing arithmetic.

### `get_product` — Get product details

| Input | Type | Rules |
| --- | --- | --- |
| `sku` | string, required | ≤ 64 chars, case-insensitive, surrounding spaces ignored. Must look like a SKU (`HB-LAP-1001`). A numeric id is refused with a hint |

Output (`ProductDetail`): the summary fields above plus `description`, `supplier_name`, `weight_kg`, `tags` and `updated_at`.

### `list_categories` — List product categories

No input. Output: `{ "categories": [ { "name": "Laptops", "product_count": 2 }, … ] }`.

The server also sends **instructions** to clients at connect time: identify products by SKU, answer only from tool results, and on `PRODUCT_API_UNAVAILABLE` say the information is unavailable instead of guessing. These are the grounding rules from docs/00 §1.6, delivered by the server itself.

### What isn't exposed, and why

| Product API feature | Exposed? | Reason |
| --- | --- | --- |
| Numeric product `id` (input and output) | No | Stock and the Backoffice use SKUs. Two identifiers would let the agent mix them up (`/products/1` returns HB-LAP-1001) |
| `simulate_delay_ms`, `force_error` | No | Testing switches for integrators, not catalog features |
| `/suppliers`, `supplier_id` filter, `min_price`/`max_price`, `sort` | No | Not needed for "list products / get details". Easy to add if the AI task needs them |
| The full `supplier` object, internal ids | No | Only `supplier_name` is useful in an answer |
| Pages larger than 25 | No | Keeps tool results small for the model's context |

---

## 3. Product API communication

| Tool | Product API call |
| --- | --- |
| `list_products` | `GET /api/v1/products?q=&category=&include_discontinued=&limit=&offset=` |
| `get_product` | `GET /api/v1/products/{SKU}` |
| `list_categories` | `GET /api/v1/categories` |
| `list_products` with a category and 0 results | also `GET /api/v1/categories`, to tell "no matches" apart from "no such category" |

- A new `httpx.AsyncClient` per call with a **5 s timeout** (`PRODUCT_API_TIMEOUT_S`).
- Every response is **validated** against the pydantic models before reaching the agent; unknown fields are dropped.
- `get_product` accepts the answer only if its `sku` **matches the requested SKU exactly** (the API also resolves ids and other paths).
- The SKU is checked against `^[A-Z0-9]+(-[A-Z0-9]+)*$` **before** any request is made, so input like `../health` or `search?q=x` never reaches the API.

---

## 4. Error handling

### 4.1 How an error reaches the agent

In the MCP SDK, raising `ToolError` from a tool produces a normal tool result with **`isError: true`** and our message as text. The model reads it like any other tool output, so it can react: fix its arguments, search instead, or tell the user.

Any **other** exception is treated as a crash, and the SDK replies only `Error executing tool <name>`, which tells the agent nothing. So `app/product_api.py` catches **every** failure (network errors, timeouts, statuses, bad JSON, unexpected shapes) and turns it into one of four coded errors. Each tool then re-raises it as a `ToolError`. An automated test checks that every error result carries one of the codes.

Errors are also logged on the server (`Tool 'get_product' failed: …`) for whoever operates it.

### 4.2 Error codes

| Code | When | Example message (after `Error executing tool <name>: `) | What the agent should do |
| --- | --- | --- | --- |
| `INVALID_ARGUMENT` | Malformed SKU, numeric id, unknown category | `INVALID_ARGUMENT: '1' looks like a numeric id. Products are identified by SKU (e.g. HB-LAP-1001); use list_products to find the SKU.` · `INVALID_ARGUMENT: Unknown category 'Spaceships'. Valid categories: Accessories, Audio, …` | Correct the call |
| *(schema validation)* | `limit` 0 or 26+, negative `offset`, `query` over 100 chars, wrong types | `1 validation error for list_productsArguments / limit / Input should be less than or equal to 25` (written by the SDK) | Correct the call (the limits are also in the input schema) |
| `PRODUCT_NOT_FOUND` | 404, or a different product came back | `PRODUCT_NOT_FOUND: No product with SKU 'HB-NOPE-0001' exists in the catalog. Check the SKU, or call list_products with a search query to find the right one.` | Search, or tell the user the product doesn't exist |
| `PRODUCT_API_UNAVAILABLE` | Connection refused, DNS failure, timeout, any 5xx (including the API's `force_error` 503, whose message is passed on) | `PRODUCT_API_UNAVAILABLE: The Product API could not be reached (ConnectError). Product information is unavailable right now: tell the user so and do not guess.` · `… did not answer within 5 s …` · `… failed with HTTP 503 (Forced simulation error.) …` | Tell the user the information is unavailable; never invent it |
| `PRODUCT_API_ERROR` | The API answered outside its contract: other 4xx, a non-JSON body, an unexpected shape | `PRODUCT_API_ERROR: The Product API returned products in an unexpected format.` | Treat as unavailable |

**Not errors:** an empty result (`total: 0, products: []`) is a valid answer ("nothing matches"), as the API contract requires us to handle. A known category with no matches is also just an empty list.

---

## 5. Manual testing

### 5.1 Steps

```bash
# 1. Start the Product API and the MCP server
docker compose up --build -d external-products-api product-mcp-server
curl http://localhost:8002/health                       # {"status":"ok"}

# 2. Run the checklist over Streamable HTTP (from product_mcp_server/, with its venv)
pip install -r requirements.txt
python -m scripts.try_tools                             # every case in §5.2
python -m scripts.try_tools tools                       # the tool definitions, as clients see them
python -m scripts.try_tools call get_product '{"sku": "hb-lap-1001"}'

# 3. Product API failure
docker compose stop external-products-api
python -m scripts.try_tools call list_products '{"query": "laptop"}'
docker compose start external-products-api              # the next call works again, no restart

# 4. Independent client: the official MCP Inspector
npx @modelcontextprotocol/inspector --cli http://localhost:8002/mcp --transport http --method tools/list
npx @modelcontextprotocol/inspector --cli http://localhost:8002/mcp --transport http \
    --method tools/call --tool-name get_product --tool-arg sku=HB-KBD-4102
npx @modelcontextprotocol/inspector     # UI: Transport "Streamable HTTP", URL http://localhost:8002/mcp
```

### 5.2 Evidence (run on Dec 7, 2026 against the live compose stack)

**Checklist** (`python -m scripts.try_tools`, abridged):

```
Connected to http://localhost:8002/mcp: tools = ['list_products', 'get_product', 'list_categories']

## Product listing works
   list_products({"limit": 3})
   OK     total=39 offset=0 limit=3 has_more=True next_offset=3
         HB-MON-2102  24 inch Compact Monitor              169.99 USD
         HB-MON-2101  27 inch Lab Monitor                  229.50 USD
         HB-SWT-6201  8-Port Managed Switch                 89.00 USD

## Listing with a search
   list_products({"query": "keyboard"})
   OK     total=2 offset=0 limit=10 has_more=False next_offset=None
         HB-KBD-4102  Compact Keyboard ES                   49.99 USD
         HB-KBD-4101  Mechanical Keyboard EN                74.00 USD

## Listing by category
   list_products({"category": "Laptops"})
   OK     total=2 offset=0 limit=10 has_more=False next_offset=None
         HB-LAP-1001  Holberton Student Laptop 14          799.00 USD
         HB-LAP-1002  Holberton Student Laptop 16          999.00 USD

## Paging
   list_products({"limit": 2, "offset": 38, "include_discontinued": true})
   OK     total=40 offset=38 limit=2 has_more=False next_offset=None

## Product detail lookup works
   get_product({"sku": "HB-LAP-1001"})
   OK     {"sku": "HB-LAP-1001", "name": "Holberton Student Laptop 14", "category": "Laptops", "brand": "Holberton",
           "unit_price": 799.0, "currency": "USD", "discontinued": false, "description": "Training catalog item …",
           "supplier_name": "Holberton Tools Co.", "weight_kg": 1.35, "tags": ["student", "portable", "linux-ready"],
           "updated_at": "2026-05-22T12:00:00Z"}

## SKU is case-insensitive
   get_product({"sku": " hb-kbd-4101 "})
   OK     {"sku": "HB-KBD-4101", "name": "Mechanical Keyboard EN", …}

## Unknown SKU
   get_product({"sku": "HB-NOPE-0001"})
   ERROR  Error executing tool get_product: PRODUCT_NOT_FOUND: No product with SKU 'HB-NOPE-0001' exists in the
          catalog. Check the SKU, or call list_products with a search query to find the right one.

## Numeric id instead of SKU
   get_product({"sku": "1"})
   ERROR  Error executing tool get_product: INVALID_ARGUMENT: '1' looks like a numeric id. Products are identified
          by SKU (e.g. HB-LAP-1001); use list_products to find the SKU.

## Malformed SKU
   get_product({"sku": "../health"})
   ERROR  Error executing tool get_product: INVALID_ARGUMENT: '../health' is not a valid SKU. SKUs look like HB-LAP-1001.

## Unknown category
   list_products({"category": "Spaceships"})
   ERROR  Error executing tool list_products: INVALID_ARGUMENT: Unknown category 'Spaceships'. Valid categories:
          Accessories, Audio, Development Kits, Displays, Furniture, Laptops, Mobile Devices, Networking, Operations,
          Power, Security, Storage, Video.

## Page size out of range
   list_products({"limit": 100})
   ERROR  Error executing tool list_products: 1 validation error for list_productsArguments
          limit
            Input should be less than or equal to 25 [type=less_than_equal, input_value=100, input_type=int]
```

**Product API stopped:**

```
$ docker compose stop external-products-api
$ python -m scripts.try_tools call list_products '{"query":"laptop"}'
ERROR  Error executing tool list_products: PRODUCT_API_UNAVAILABLE: The Product API could not be reached (ConnectError). Product information is unavailable right now: tell the user so and do not guess.
$ python -m scripts.try_tools call get_product '{"sku":"HB-LAP-1001"}'
ERROR  Error executing tool get_product: PRODUCT_API_UNAVAILABLE: The Product API could not be reached (ConnectError). …
$ python -m scripts.try_tools call list_categories '{}'
ERROR  Error executing tool list_categories: PRODUCT_API_UNAVAILABLE: The Product API could not be reached (ConnectError). …
$ docker compose start external-products-api
$ python -m scripts.try_tools call get_product '{"sku":"HB-LAP-1001"}'
OK     {"sku": "HB-LAP-1001", "name": "Holberton Student Laptop 14", …}        ← recovers without restarting the MCP server
```

Server log for the same calls: `Tool 'list_products' failed: '… PRODUCT_API_UNAVAILABLE: …'`.

**MCP Inspector 2.18.0 (CLI):** `tools/list` returned the three tools with `readOnlyHint: true`. `tools/call get_product sku=HB-KBD-4102` returned `"isError": false` and a `structuredContent` that matches the output schema:

```json
{ "structuredContent": { "sku": "HB-KBD-4102", "name": "Compact Keyboard ES", "category": "Accessories", "brand": "Campus",
    "unit_price": 49.99, "currency": "USD", "discontinued": false,
    "description": "Training catalog item for HBntory integration: compact keyboard es.",
    "supplier_name": "Campus Components", "weight_kg": 0.65, "tags": ["keyboard", "spanish", "compact"],
    "updated_at": "2026-05-22T12:00:00Z" },
  "isError": false }
```

**Host header check** (`POST /mcp` with `tools/list`): `Host: evil.example` → **421**. `Host: localhost:8002` → 200. `Host: product-mcp-server:8002` → 200.

**Slow API and 503s.** The tools deliberately don't expose the API's `simulate_delay_ms` and `force_error` switches, so these two cases are covered by the automated tests below (a mocked timeout, and the API's real 503 `{"error": "supplier_unavailable", "message": "Forced simulation error."}` body).

### 5.3 Automated tests (34, `pytest -q` in `product_mcp_server/`)

Every test calls the tools **through an MCP client session** (`mcp.Client` connected in-process), with the Product API mocked by `respx`:

- **Definitions:** the three tools, read-only annotations, output schemas, `limit` bounds, no `id` exposed.
- **Listing:** filters passed through, paging fields, unneeded fields dropped, an empty list is not an error, unknown vs. known-but-empty category, out-of-range arguments rejected before any request.
- **Details:** success, case-insensitive SKU, 404 → `PRODUCT_NOT_FOUND`, a different product returned → `PRODUCT_NOT_FOUND`, five invalid identifiers rejected **without contacting the API**.
- **Failures** (4 kinds × 3 tools): connection refused, timeout, 503 with the API's message, 500 HTML → `PRODUCT_API_UNAVAILABLE` with "do not guess".
- **Undocumented answers:** 400, a non-JSON 200, a wrong shape → `PRODUCT_API_ERROR`.

## 6. Next

- Stock tools: done in Task 5 (`list_branches`, `get_product_stock`, `get_branch_stock`, `find_branches_for_order`, through the read-only role). See docs/05 §3.
- The AI Query Service connects to `http://product-mcp-server:8002/mcp` with `mcp.Client`.
