# Task 3 — Backoffice Functionalities

Dec 7, 2026 · @Daniel Garcia

## Summary

- **Interface approach: server-side rendering** (FastAPI + Jinja2 templates, HTML forms, one stylesheet, no JavaScript framework). Every page is built on the server after authorization, and every change is validated on the server (§1).
- **Branch users** can add, remove, list and check stock. Every page shows **"You are operating on MTY-01 · Monterrey Centro"**, and every message names the branch. The backend never reads a branch from the request (§2).
- **The admin** can list users, create branch users, assign or change their branch, change their password, and soft-delete them. A soft-deleted user can't log in, and their branch's **stock records stay untouched** (§3).
- **Product API integration:**
  - a **searchable product catalog** (search, category filter, pages) showing this branch's quantity and an "Add" button on each row,
  - live names and prices in the stock table,
  - a SKU autocomplete, and
  - product details when checking a product's stock.
  Nothing about products is stored locally; the DB keeps only `product_sku` (§4).
- **Verified:** 103 pytest tests (19 new), the live stack on PostgreSQL 16 with the real Product API, and screenshots at desktop and phone widths.

---

## 1. Interface and backend approach

### 1.1 Why server-side rendering

The brief allows "REST API + lightweight HTML/CSS/JS" or "SSR". We chose **SSR** (decision D1 in docs/00):

| | SSR (chosen) | REST + JS frontend |
| --- | --- | --- |
| Authorization | The server decides what the HTML contains. A page is only built after `require_admin` / `require_common` pass | Same checks needed on every API endpoint, **plus** UI logic to hide things. Two places that can drift apart |
| Validation | One place: the service layer. Its error message goes straight into the page | Server validation, plus client-side validation to feel responsive, plus mapping JSON errors to the UI |
| Auth mechanism | Session cookie, works with plain forms (docs/02 §1.2) | Token or cookie, plus CSRF handling in JS |
| Code and deployment | One service, one language, no build step | API, static frontend, CORS or a proxy |
| Cost | Full page reload on each action | Smoother, more interactive pages |

The brief says *"you must not prioritize visual complexity over correctness, validation, and authorization."* SSR keeps all three in one backend codebase with the fewest moving parts. The cost, full page reloads, doesn't matter for an internal tool.

### 1.2 How a request flows

```mermaid
flowchart LR
    B[Browser form] -- "POST + csrf_token" --> R[Route]
    R -- "require_admin / require_common" --> G{allowed?}
    G -- no --> F[403 page or redirect to /login]
    G -- yes --> S[Service: validate + apply rules]
    S -- "rule broken" --> E[rollback + error message]
    S -- ok --> C[commit + success message]
    E & C -- "303 redirect" --> P[GET page shows the message once]
```

- **Post/Redirect/Get:** every change is a POST that ends in a redirect to a GET page. Refreshing the page never repeats an operation.
- **Flash messages:** the result shows once, on the next page: green for success, red for a rule violation, amber for a Product API problem.
- **Validation in three layers:**
  1. HTML attributes (`required`, `min="1"`, `pattern`), for convenience only.
  2. The **service layer**, which is authoritative: `stock_service`, `user_service`.
  3. **Database constraints**, the final safeguard (docs/01).
  Bypassing the form (curl, a modified page) still hits layers 2 and 3.
- **Errors** are HTML pages too: 403 (wrong role), 404 (unknown user), 400 (an invalid value in the URL, such as `?page=abc`).

### 1.3 Pages

| Page | Who | Purpose |
| --- | --- | --- |
| `/login` | everyone | Log in |
| `/stock` | branch user | Add, remove, and check stock for the branch, plus the table of products currently in stock |
| `/stock/products` | branch user | Product catalog from the Product API: search, category filter, paging, this branch's quantities, add from the list |
| `/admin/users` | admin | User list (`?show_deleted=true` to include deleted users), with edit and delete actions |
| `/admin/users/new`, `/admin/users/{id}/edit` | admin | Create a branch user; change username, branch or password |

---

## 2. Branch user stock operations

| Brief | How | Code |
| --- | --- | --- |
| Add stock to their branch | Form on `/stock` (SKU with autocomplete), or the **Add** button next to any product in the catalog. The SKU must exist in the Product API, and the quantity must be a positive whole number | `POST /stock/add` → `stock_service.add_stock` |
| Remove stock from their branch | Form on `/stock`, with a dropdown of the products in stock (SKU · name · quantity). The quantity can't exceed what's available, and the row is locked during the update | `POST /stock/remove` → `stock_service.remove_stock` |
| List products in stock | Table on `/stock`: SKU, name, category and price (from the API), quantity, and last change. Only rows with quantity > 0 | `stock_service.list_my_stock` |
| Check a product's quantity | "Consult a product" on `/stock`: this branch's quantity plus the product's details. Each catalog row also links here | `GET /stock?sku=` → `stock_service.consult_stock` |

**Making the branch obvious.** Every stock page opens with a banner: *"You are operating on MTY-01 · Monterrey Centro"*, with the address and *"Every change on this page applies to this branch only."* Form titles say "Add stock to MTY-01" and "Remove stock from MTY-01". Catalog columns read "In MTY-01" and "Add to MTY-01". Result messages name the branch: *"Added 2 unit(s) of HB-LAP-1001 to MTY-01. 16 in stock now."* The top bar shows the user and their branch on every page.

**Blocking other branches** (details in docs/02 §3). No stock form or URL carries a branch. The service always uses `branch_of(session user)`, so a hand-crafted `branch_id` field is ignored (tested). The only other redirect target accepted, `return_to` (used to come back to the catalog), is limited to `/stock` pages, so it can't send users to another site (tested with `https://…`, `//…` and `/admin/…`).

---

## 3. Admin user management

| Brief | How |
| --- | --- |
| List users | `/admin/users`: username, role, branch, status. Deleted users are hidden unless "Show deleted users" is on |
| Create common users | `/admin/users/new`: username (3–50 characters, unique ignoring case), password (8+ characters, stored as argon2id), branch (required). Only branch users can be created; the single admin comes from the seed |
| Assign users to branches | Chosen when creating, and changeable when editing. The DB requires every branch user to have exactly one branch |
| Change a user's branch | Edit page, "Branch". It takes effect on the user's next request, with no need to log in again, because the branch is read from the DB every time |
| Change a user's password | Edit page, "New password" (leave empty to keep the current one). Saving it **ends the user's open sessions** (docs/02 §1.1) |
| Soft-delete users | "Delete" (with a confirmation) sets `users.deleted_at`. The row stays. The admin can't be deleted |

### 3.1 What soft delete guarantees

- **The user can't log in.** `authenticate` rejects users with `deleted_at` set, and any session they already have ends on their next request.
- **Stock records aren't deleted.** In the schema, stock belongs to a **branch**, not to a user (`stock.branch_id`; there's no user column on `stock`). So deleting a user has nothing to cascade to, and the user row isn't removed anyway. The test `test_soft_delete_keeps_stock_records` adds stock as a user, deletes the user, and checks that the quantity is unchanged.
- **History stays readable.** The username stays reserved, so it can't be reused by someone else (docs/01 §1.2).
- **Deleted users can't be edited.** Their edit page redirects with a message.

**Moving a user to another branch** works the same way: the user's next operations apply to the new branch, and the old branch keeps all its stock (`test_moving_a_user_moves_their_work_not_the_stock`).

---

## 4. Product API integration

### 4.1 Where it's used

| Place | What the user sees | API call |
| --- | --- | --- |
| **Product catalog** `/stock/products` | Search by name, SKU, description or tag. Category filter, include-discontinued option, pages of 20. Each row shows SKU, name, brand, supplier, category, price, **quantity in this branch** and an Add form | `GET /api/v1/products?q=&category=&include_discontinued=&limit=20&offset=`, `GET /api/v1/categories` |
| Stock table on `/stock` | Name, category and price next to each SKU | `GET /api/v1/products?include_discontinued=true&limit=100` (one request for the whole catalog, paged if it ever exceeds 100) |
| Add form | SKU autocomplete listing active products (SKU and name) | same catalog request |
| Remove form | Dropdown of "SKU · name (quantity)" | same catalog request |
| Check a product | Name, category, brand, price, discontinued badge | same catalog request |
| Adding stock | The SKU is checked to exist first, and must match exactly | `GET /api/v1/products/{sku}` |

### 4.2 Nothing is stored locally

Product details live only in the request that displays them. The `stock` table has `product_sku` and `quantity` and nothing else about the product (docs/01). Nothing is cached in the DB. The pages say so: *"Live from the Product API · nothing here is stored locally."*

### 4.3 When the API misbehaves

| Situation | Behavior |
| --- | --- |
| API down or returning 5xx while **viewing** | Pages still load. The stock table shows SKUs and quantities with a warning; the catalog shows a "can't be shown" message. Removing and checking stock still work |
| API down while **adding** | The add is refused ("fail closed"). Nothing is written, and the message says why |
| Unknown SKU, or a numeric id like `1` | "Product … does not exist in the Product API." |
| Discontinued product | Hidden in the catalog by default (opt-in checkbox). Shown with a badge wherever it appears in stock |
| Slow API | 5 s timeout (`PRODUCT_API_TIMEOUT_S`), then treated as down |

---

## 5. Verification

- **`pytest` (103 tests, SQLite in memory).** Task 3 added 19:
  - the branch banner on both stock pages, and messages naming the branch;
  - soft delete keeping stock records, and the deleted user unable to log in;
  - moving a user: new work goes to the new branch, and the old branch keeps its stock;
  - the catalog: API details plus this branch's quantities, discontinued products hidden by default, search, category filter, no-results message, API down;
  - adding from the catalog returns to it, and `return_to` can't leave the `/stock` pages (4 attempts);
  - HTML 400 pages for invalid URL values;
  - `ProductClient` search parameters and categories (respx).
  The generated authorization tests from Task 2 picked up the new `/stock/products` route automatically: anonymous → login, admin → 403.
- **Live stack** (`docker compose up`, PostgreSQL 16, real Product API): the smoke test from Task 2 passed again, including 10 concurrent removals ending at exactly 0. Pages were checked in Chrome at 1280 px and at phone width (390 px, where tables scroll sideways).

## 6. Limitations and possible next steps

- The stock page fetches the catalog on every load (about 40 products, one request). A short in-memory cache would cut that; it was left out to keep "always live" simple.
- No undo for soft delete (the row is kept, so a "restore" action would be small).
- No stock movement history (optional in the MVP plan; it would need a new table).
