# Task 7 — Integration and Testing

Dec 7, 2026 · @Daniel Garcia

## Summary

- **The whole system runs with one command** (`docker compose up --build`). It was **verified from a fresh install**: a separate compose project with an empty database volume came up in **19 s**, applied the migration, seeded the data, created the read-only role, and passed every check below.
- **`integration/check_system.py`** checks the running stack end to end. It covers the 6 integration-flow checks plus **all 13 critical scenarios** in the brief, the way real users and clients do: browser-style form posts, MCP over HTTP, the public page's `/api/ask`, and a real Chrome session. It writes [`docs/test-evidence/integration-report.md`](test-evidence/integration-report.md). **Result: 19/19 passed.**
- **210 automated tests** across the four services (103 + 62 + 29 + 16), all passing. The full list is in [`docs/test-evidence/unit-tests.md`](test-evidence/unit-tests.md).
- Each critical scenario is covered **both** by unit or service tests (fast, isolated, run on every change) **and** by the live check (the real stack: PostgreSQL, the provided Product API, Gemini) (§3).

---

## 1. Testing strategy

| Level | What | Where | Count | Runs against |
| --- | --- | --- | --- | --- |
| Unit and service | Business rules, authorization, error mapping, agent logic | `*/tests/` | 210 | SQLite in memory, mocked Product API (respx), fake stock DB, scripted LLM: **no network, about 30 s in total** |
| Integration (live) | The complete flow and the 13 critical scenarios | `integration/check_system.py` | 19 checks | The running compose stack: PostgreSQL 16, the provided Product API, the MCP server, Gemini, nginx, Chrome |
| Manual / UX | Realistic questions in the browser, failure states, phone layout | docs/06 §3, docs/04 §5 | — | The running stack, screenshots in `docs/images/` |

Critical backend logic (stock rules, authorization, password handling, the order planner, MCP error mapping, the agent's grounding check) is tested automatically, as the brief recommends. The live check adds what unit tests can't show: that the real services, real database, real Product API and real LLM work together.

## 2. Integrating the complete flow

The brief's flow, as checked by `integration/check_system.py` (all passed on the fresh install, Dec 7, 2026):

| Flow step | How it's checked | Result |
| --- | --- | --- |
| Product API is running | `GET :5001/health` | ✅ `{'status': 'ok', 'products': 40, 'suppliers': 5}` |
| Backoffice database is initialized | The branches readable through MCP (read-only role); seeded users log in | ✅ the 3 branches, migration `0001_initial`, the seed, the read-only role |
| Backoffice users can authenticate | `admin` and `mty_clerk` log in; a wrong password is refused | ✅ admin → `/admin/users`, clerk → `/stock`, wrong password → 401 |
| Common users can manage branch stock | Scenarios 1–4 | ✅ |
| Admin can manage users | Scenarios 5–7 | ✅ |
| Product MCP Server can access product data | `get_product` over MCP equals the Product API's own answer; `get_product_stock` reads the DB | ✅ "Holberton Student Laptop 14", 799.0 USD; 7 units in 2 branches |
| AI Query Service can answer with product and stock data | Scenarios 10–13, each answer checked against the DB values | ✅ |
| Client Web Interface can display answers | Chrome types a question on `:8080`; the answer appears | ✅ screenshot [`client-web-answer.png`](test-evidence/client-web-answer.png) |

Integration wasn't left to the end. Each task was run in the full compose stack as soon as it was built: the Backoffice in Task 2, the MCP server in Task 4, the AI service in Task 5, and the page in Task 6. Real integration bugs were found that way and fixed: the Product API's numeric-id lookup, Windows' native PostgreSQL taking port 5432, a retired Gemini model, nginx hanging 60 s on a stopped container, and the spinner that never hid.

### Fresh-install run

```bash
docker compose stop                                     # the dev stack, data kept
docker compose -p hbntory-fresh up --build -d           # new project = new, empty DB volume
python integration/check_system.py --project hbntory-fresh
docker compose -p hbntory-fresh down -v                 # remove it again
```

`backoffice-migrate` log on that run: `Running upgrade -> 0001_initial` → `+ branch MTY-01 … GDL-01` → `+ admin 'admin'` → 3 demo users → 16 stock rows → `+ role hbntory_readonly`, then exit 0. The other services started only after it succeeded (`service_completed_successfully`).

## 3. Critical scenarios: coverage and results

| # | Scenario | Live check (result) | Automated tests |
| --- | --- | --- | --- |
| 1 | Common user adds valid stock | ✅ `mty_clerk` added 3 × HB-SSD-7101: 4 → 7. Message: "Added 3 unit(s) of HB-SSD-7101 to MTY-01. 7 in stock now." | backoffice `test_web::test_add_and_remove_stock`, `test_stock_rules::test_add_then_add_accumulates`, `test_invalid_add_is_rejected` (4 cases), `test_add_fails_closed_when_product_api_is_down` |
| 2 | Common user removes valid stock | ✅ 7 → 4. "Removed 3 unit(s) … from MTY-01. 4 in stock now." | `test_web::test_add_and_remove_stock`, `test_stock_rules::test_remove_to_zero_hides_from_listing`, `test_remove_missing_row` |
| 3 | Cannot remove more stock than available | ✅ removing 5 of 4 was refused: "Cannot remove 5 unit(s) of HB-SSD-7101: only 4 available." Still 4 | `test_stock_rules::test_cannot_remove_more_than_available`, `test_web::test_cannot_remove_more_than_available`, `test_stock_rules::test_db_rejects_negative_quantity` (DB CHECK), plus a live run of **10 concurrent removals of 5 units → exactly 0** (docs/02) |
| 4 | Cannot operate on another branch | ✅ a crafted `branch_id` of CDMX-01 was ignored: CDMX-01 unchanged, and the unit went to the user's own MTY-01. `/admin/users` → 403 | `test_web::test_branch_comes_from_session_not_form`, `test_listing_shows_only_own_branch_with_stock`, `test_consult_stock`, `test_stock_rules::test_user_only_sees_own_branch`, `test_moving_a_user_moves_their_work_not_the_stock` |
| 5 | Admin can create a common user | ✅ created `it_c99ca9` in CDMX-01; they logged in and landed on CDMX-01 stock | `test_web::test_admin_creates_branch_user_who_can_log_in`, `test_create_user_validation` (5 cases), `test_user_service_refuses_non_admin_actor` |
| 6 | Admin can soft-delete a user | ✅ hidden from the active list, shown as "Deleted" with `show_deleted`, row kept | `test_web::test_soft_delete_keeps_the_row`, `test_soft_delete_keeps_stock_records`, `test_admin_cannot_be_deleted` |
| 7 | Deleted user cannot log in | ✅ login → 401; their open session → redirected to `/login` | `test_web::test_deleted_user_cannot_log_in`, `test_deleted_user_loses_open_session`, `test_stock_rules::test_deleted_user_cannot_manage_stock` |
| 8 | Admin cannot manage stock | ✅ `GET /stock` → 403, `POST /stock/add` → 403, stock unchanged | `test_web::test_admin_is_forbidden_on_every_stock_route` (generated from the route list), `test_admin_gets_403_on_stock_routes`, `test_stock_rules::test_admin_cannot_manage_stock` |
| 9 | Product details come from the external API | ✅ the Backoffice shows "External SSD 1TB" at 99.99 USD, the Product API's own values; the DB has only `product_sku` and `quantity` | backoffice `test_catalog_shows_api_details_and_branch_quantity`, `test_product_client.py` (6); MCP `test_tools.py` (34); `test_numeric_id_is_not_a_sku` |
| 10 | AI answers where a product is available | ✅ "Mechanical Keyboard EN (HB-KBD-4101) … CDMX Reforma (CDMX-01): 4 units · Monterrey Centro (MTY-01): 10 units", matching the DB | MCP `test_stock_tools::test_product_stock_across_branches`; ai `test_agent::test_product_details_flow_uses_tools_and_records_them`, `test_api::test_ask_returns_a_grounded_answer` |
| 11 | AI answers what products a branch has | ✅ all 5 GDL-01 products with the right units (3, 9, 6, 2, 20) | MCP `test_stock_tools::test_branch_stock_by_code_or_name` (4 cases), `test_branch_not_found_lists_branches`, `test_ambiguous_branch` |
| 12 | AI is clear about unknown products | ✅ HB-ZZZ-9999 → "That product does not exist." · flying cars → "No matching product is in the catalog." | MCP `test_get_product_not_found`, `test_product_stock_unknown_sku`, `test_invalid_identifiers_never_reach_the_api` (5); ai `test_tool_errors_reach_the_model_and_the_record`, `test_sku_not_returned_by_any_tool_triggers_one_retry`, `test_answer_still_ungrounded_after_retry_is_replaced` |
| 13 | AI is clear when information is unavailable | ✅ with the Product API container **stopped during the question**: "Product information is unavailable right now." | MCP `test_api_down_is_reported_clearly` (12 cases), `test_stock_db_down_is_reported_clearly` (4); ai `test_mcp_server_unreachable`, `test_llm_not_configured`, `test_llm_failing_mid_answer`; client `failure: 502 HTML page from nginx`, `network failure`, `the client gives up after its timeout` |

The full answers are quoted in [`integration-report.md`](test-evidence/integration-report.md) under "Evidence".

## 4. Running the tests

```bash
# Unit and service tests (no running stack needed)
cd backoffice         && pytest -q      # 103
cd product_mcp_server && pytest -q      # 62
cd ai_service         && pytest -q      # 29
cd client_web         && node --test tests/   # 16

# Live integration check (stack running; stops and restarts the Product API once)
pip install -r integration/requirements.txt
python integration/check_system.py      # --no-outage to skip the Product API stop
```

The integration check reads the admin and demo passwords from `.env`. It leaves no net stock change, and the one user it creates ends up soft-deleted. It uses the installed Chrome for the browser step (or `playwright install chromium`); without Playwright that step is skipped and reported as such.

## 5. Notes on the AI checks

LLM answers vary in wording, so the integration check compares **facts**, not text. Every branch and quantity, or every SKU and quantity, that the database reports (read through MCP at the moment of the check) must appear in the answer. "Unknown" answers must contain a negation and no price. "Unavailable" answers must say *unavailable*. Gemini's free tier adds 5–20 s per question, which is why the whole run takes about 2 minutes.
