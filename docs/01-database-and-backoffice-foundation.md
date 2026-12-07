# Task 1 — Database Design & Backoffice Foundation

Dec 7, 2026 · @Daniel Garcia

## Summary

- **3 tables: `branches`, `users` and `stock`.** There's no product table, and no other tables, since every requirement fits in these three.
- **The DB enforces the business rules itself:**
  - a common user has exactly one branch, and the admin has none
  - only one admin can exist
  - stock is never negative
  - there's one stock row per branch and SKU
- **Soft delete** is the `users.deleted_at` timestamp. Rows are never removed.
- **Initial data** comes from an Alembic migration plus an idempotent seed script. Passwords come from environment variables and are stored as **argon2id** hashes.
- **Validation is layered:** a service layer applies the rules and gives clear errors, and DB constraints are the final safeguard.
- **Verified** with 24 passing pytest tests and an end-to-end run on PostgreSQL 16 against the real Product API.

---

## 1. Database schema

```mermaid
erDiagram
    BRANCHES ||--o{ USERS : "employs (common users only)"
    BRANCHES ||--o{ STOCK : holds
    BRANCHES {
        int id PK
        varchar(20) code UK "e.g. MTY-01"
        varchar(100) name
        varchar(255) address "nullable"
        timestamptz created_at
        timestamptz updated_at
    }
    USERS {
        int id PK
        varchar(50) username UK
        varchar(255) password_hash "argon2id"
        varchar(10) role "admin | common"
        int branch_id FK "NULL for admin"
        timestamptz deleted_at "NULL = active"
        timestamptz created_at
        timestamptz updated_at
    }
    STOCK {
        int id PK
        int branch_id FK
        varchar(64) product_sku "external id, e.g. HB-LAP-1001"
        int quantity "CHECK >= 0"
        timestamptz created_at
        timestamptz updated_at
    }
```

### 1.1 Constraints → requirements

| Requirement | How the schema enforces it |
| --- | --- |
| A common user belongs to exactly one branch | `ck_users_role_branch`: `role='common'` requires `branch_id IS NOT NULL`, and `branch_id` is a single FK |
| The admin isn't assigned stock management | The same CHECK forces `branch_id IS NULL` for `admin`. Since every stock operation needs the user's branch, the admin has nothing to operate on, and the service layer also rejects the admin explicitly |
| Only one admin | Partial unique index `uq_users_single_admin ON users(role) WHERE role='admin'` |
| Stock is tied to a branch and an external product id | `stock.branch_id` FK plus `stock.product_sku`, with `uq_stock_branch_sku (branch_id, product_sku)` |
| Product details aren't stored | Only `product_sku` exists. Name, price, description and the rest are always fetched from the Product API |
| Stock is never negative | `ck_stock_quantity_non_negative CHECK (quantity >= 0)` |
| Soft delete | `users.deleted_at`, where NULL means active. FKs use `ON DELETE RESTRICT`, so a branch can't be dropped while it still has users or stock |

### 1.2 Field choices

- **`product_sku` instead of the numeric product `id`:**
  - The API accepts either one.
  - The SKU is stable and readable, and users may type it in questions to the AI.
  - An index on `product_sku` speeds up "which branch has X?" queries.
- **`deleted_at` instead of an `is_active` boolean:** one column says both whether the user is deleted and when.
  - A deleted user keeps their username, which avoids confusion in later records.
- **`created_at` and `updated_at`** on every table, for basic traceability (when a user changed or stock last moved).
- **`branches.address`** is local company data, not product data. The AI can use it to answer "which branch should I visit?"
- **`role`** is stored as a string with a CHECK constraint, not a native PG enum. That's portable (the tests use SQLite) and easy to migrate.
- **Left out on purpose:**
  - A stock movements or audit table: not required, and listed as optional in the MVP.
  - A roles table: there are only two fixed roles.
  - Any product table: forbidden.

---

## 2. SQLAlchemy models

`backoffice/app/models.py` uses SQLAlchemy 2.0 typed `Mapped[...]` models:

- **`Branch`** has `users` (one-to-many) and `stock_items` (one-to-many).
- **`User`** has `branch` (many-to-one, nullable). It also has the helpers `is_active` and `is_admin`, and a `UserRole` enum.
- **`Stock`** has `branch` (many-to-one), `product_sku` and `quantity`.
- A shared `TimestampMixin` supplies `created_at`/`updated_at` with `server_default=now()` and `onupdate=now()`.
- A metadata naming convention gives every constraint a predictable name, which keeps migrations stable.

---

## 3. Initialization strategy

| Step | Tool | What it does |
| --- | --- | --- |
| Schema | **Alembic** `0001_initial_schema` | Creates the tables, constraints and indexes. Supports `upgrade` and `downgrade` |
| Data | `python -m scripts.seed` | Seeds 3 branches (MTY-01, CDMX-01, GDL-01), the `admin`, one optional demo user per branch, and 16 stock rows with real SKUs |
| Docker | `backoffice-migrate` one-shot service | Runs `alembic upgrade head && python -m scripts.seed` once `db` is healthy |

**Seed guarantees**

- **Idempotent:** existing branches, users and stock rows are skipped, so re-running never duplicates quantities or resets passwords.
- **No plain-text passwords:**
  - `ADMIN_PASSWORD` and `DEMO_USER_PASSWORD` come from `.env`, which isn't committed (`.env.example` is), and are hashed with argon2id before insertion.
  - The script refuses to create the admin if `ADMIN_PASSWORD` isn't set.
- **Valid sample stock:**
  - Seeding calls the same `add_stock_to_branch` service as the app, so the sample SKUs are checked against the Product API.
  - `--skip-product-check` exists for when the API isn't running.

---

## 4. Stock validation rules

### 4.1 The rules

| Rule | Where | Error |
| --- | --- | --- |
| Quantity is a positive integer (rejects 0, negatives, decimals, text and booleans; accepts digit strings from forms) | Service: `parse_quantity` | `InvalidQuantity` |
| SKU is well formed and normalised (trimmed, uppercased) | Service: `normalize_sku` | `InvalidSku` |
| The branch exists | Service: `_require_branch`, plus the DB FK | `BranchNotFound` |
| The SKU exists in the Product API (when **adding**) | Service, through `ProductClient` (`GET /api/v1/products/{sku}`; a 404 means not found) | `ProductNotFound` |
| The Product API is down → the add is refused (fail closed) | Service | `ProductServiceUnavailable` |
| A removal can't exceed the available quantity | Service, with a row lock (`SELECT … FOR UPDATE`) | `InsufficientStock` (says how many are available) |
| Stock never goes below zero | **DB** `CHECK (quantity >= 0)` | `IntegrityError` |
| Only active common users, and only on their own branch | Service: `branch_of(user)`. The branch comes from the logged-in user, never from input | `NotAllowed` |

### 4.2 Why this placement

- **Service layer (`stock_service.py`) as the main place:**
  - Every caller (Backoffice routes, the seed script, tests) goes through the same functions.
  - Error messages are precise and readable, so the UI can show them as they are.
  - The Product API check can only happen in application code.
- **The database as the final safeguard:**
  - The CHECK, UNIQUE and FK constraints hold even if someone writes SQL directly or a bug skips the service.
  - The row lock, together with the CHECK, prevents two simultaneous removals from both succeeding.
- **The Product API check only on add:**
  - Removing or consulting only needs the local row.
  - This way a branch can still remove stock of a product that was later discontinued, or while the API is down.
- **Zero-quantity rows are kept, not deleted.** "Products in stock" listings filter on `quantity > 0`.

---

## 5. Verification

- **`pytest` (24 tests, SQLite in memory):**
  - schema constraints (role/branch, one admin, negative quantity, duplicate rows)
  - argon2id hashing
  - every stock rule, including invalid quantities, an unknown SKU, the API being down, admin or deleted users, and branch isolation
- **PostgreSQL 16 end to end:**
  - `alembic upgrade`, `downgrade` and `check` all ran, and `check` found no drift between the models and the migration.
  - The seed ran twice and stayed idempotent.
  - Running SQL directly against the DB confirmed that a negative quantity, a second admin, and a common user without a branch are all rejected.
- **Real Product API:** the 16 seeded SKUs were checked, and the fake SKU `HB-FAKE-0001` was rejected.
