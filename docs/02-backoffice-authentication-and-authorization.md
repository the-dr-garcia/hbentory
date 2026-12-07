# Task 2 — Backoffice Authentication and Authorization

Dec 7, 2026 · @Daniel Garcia

## Summary

- **Authentication:** a login form checks credentials with **argon2id**. On success the user gets a **server-side-verified session cookie**: signed, `HttpOnly`, `SameSite=Lax`, 8 h. Deleted users are rejected at login, and an open session dies on its next request once the user is deleted or their password changes.
- **Session, not token**, because the Backoffice is a server-rendered app in one origin: the browser manages the cookie, and there's no token to store in JavaScript (§1.2).
- **Passwords:** argon2id with a random 16-byte salt per password, 64 MiB of memory, 3 passes, 4 lanes. Only the encoded hash is stored. Hashes made with older parameters are upgraded at the next login (§2).
- **Authorization** is enforced in the backend at two layers: a role guard on every router (`require_admin`, `require_common`), and checks again inside the services (`branch_of`, `_require_admin`). A branch user's branch always comes from their session, never from the request (§3).
- **Verified:** 84 pytest tests. These include authorization tests generated from the app's own route list, so every route is checked as anonymous, as admin and as branch user, including routes added later. A live run on PostgreSQL 16 confirmed the same.

---

## 1. Authentication

### 1.1 How login works

```mermaid
sequenceDiagram
    participant B as Browser
    participant BO as Backoffice
    participant DB as PostgreSQL
    B->>BO: GET /login
    BO-->>B: form + CSRF token (in an anonymous session)
    B->>BO: POST /login (username, password, csrf_token)
    BO->>DB: SELECT user WHERE lower(username) = ?
    BO->>BO: argon2id verify (≈40 ms), and check deleted_at IS NULL
    alt valid and active
        BO->>BO: new session {uid, password fingerprint, new CSRF token}
        BO-->>B: 303 → /admin/users or /stock, Set-Cookie hbntory_session
    else wrong user, wrong password, or deleted
        BO-->>B: 401 "Invalid username or password."
    end
    B->>BO: any later request (cookie)
    BO->>DB: load user by uid, re-check active + fingerprint
```

| Requirement | How it's met | Code |
| --- | --- | --- |
| Verify credentials securely | argon2id verification (§2). One generic error for every failure. An unknown username still runs one argon2 verification, so response time doesn't reveal whether a username exists. Usernames match case-insensitively | `user_service.authenticate` |
| Reject deleted users | `authenticate` returns nothing when `deleted_at` is set. **Also on every request:** `get_optional_user` reloads the user and drops the session if they've been deleted since login | `user_service.authenticate`, `deps.get_optional_user` |
| Establish a session | Starlette `SessionMiddleware`: a cookie signed (HMAC) with `SESSION_SECRET`, holding only the user id, a password fingerprint and the CSRF token. The session is replaced at login (no session fixation) and cleared at logout | `deps.start_session`, `main.py` |
| Protect routes from anonymous access | Every route except `/login`, `/logout` and `/health` depends on `require_user` (through `require_admin` / `require_common`). Without a valid session it redirects to `/login` | `deps.require_user` |

**Cookie settings:**
- `HttpOnly`, so page scripts can't read it.
- `SameSite=Lax`, so it isn't sent on cross-site form posts.
- `Max-Age` of 8 hours.
- `Secure` is turned on with `SESSION_HTTPS_ONLY=true` when served over HTTPS.

**Password changes end sessions.** The session stores a short SHA-256 fingerprint of the user's current password hash. If the admin resets a password, the stored hash (and its random salt) changes, the fingerprint stops matching, and every session opened with the old password ends. When the admin changes their own password, their session is re-issued.

**CSRF.** Every POST form carries a random per-session token (rotated at login), compared in constant time. This sits on top of `SameSite=Lax`.

### 1.2 Why sessions, not tokens

| | Session cookie (chosen) | Token (e.g. JWT in `Authorization` header) |
| --- | --- | --- |
| Fits the client | The Backoffice is **server-rendered HTML forms** (decision D1 in docs/00). Browsers send cookies on every navigation and form post with no client code | Plain HTML links and forms can't attach an `Authorization` header, so we'd need JavaScript on every page, or a token in a cookie (which is a session again) |
| Where the secret lives | `HttpOnly` cookie, out of reach of page scripts | Usually `localStorage`, readable by any script that gets injected (XSS) |
| Deleting a user or changing a password | Takes effect **on the next request**: the user is reloaded and checked each time | A JWT stays valid until it expires, unless we add a denylist (server state, which is what tokens were meant to avoid) |
| Cost | One indexed DB lookup per request, negligible for an internal tool | No lookup, but the revocation problem above |
| What tokens are good at | — | Many clients (mobile apps, third-party APIs) or many services checking the same credential. We have neither: one web app, one origin |

So the main benefit of tokens, stateless checks across many services or clients, doesn't apply here. Sessions give us simpler code, a safer place for the credential, and immediate revocation.

**Trade-off we accept:** the cookie is signed but stateless. A *copied* cookie stays valid until it expires (8 h) or until the user is deleted or their password changes. Logout clears the browser's cookie but can't revoke a copy taken earlier. A server-side session table would close that gap, at the cost of a new table (docs/01 asks for no extra tables without a requirement).

---

## 2. Password storage

### 2.1 Mechanism

**Argon2id** through `argon2-cffi` (`app/security.py`). Argon2 won the 2015 Password Hashing Competition, it's specified in RFC 9106, and OWASP lists argon2id as its first choice for password storage.

| Parameter | Value | Meaning |
| --- | --- | --- |
| Variant | argon2**id** | A hybrid: resists GPU attacks (like Argon2d) and side-channel attacks (like Argon2i) |
| Memory (`m`) | 65536 KiB = **64 MiB** | Every single guess must fill 64 MiB of RAM |
| Iterations (`t`) | 3 | Passes over that memory |
| Parallelism (`p`) | 4 | Lanes computed in parallel |
| Salt | 16 random bytes, new for every hash | From the OS random number generator |
| Output | 32 bytes | |

These are argon2-cffi 25.1's defaults, which follow RFC 9106's recommended low-memory profile. One hash or verification takes about **40 ms** on a development laptop.

### 2.2 How a password is hashed

`hash_password(plain)` → `PasswordHasher().hash(plain)`:

1. Generate a fresh random 16-byte salt.
2. Run argon2id over the password and salt with the parameters above.
3. Encode everything needed to verify later into **one string**, which is what goes into `users.password_hash`:

```
$argon2id$v=19$m=65536,t=3,p=4$l1fM+q3Xo+4IKZvykmDaLQ$fe5mclQq6OCukYJnxjn82glWIlk7NO+yb6VBdq/brw8
 └ variant └ version └ cost parameters └ salt (base64)   └ hash (base64)
```

The plain password is never stored or logged. The seed reads the initial passwords from environment variables and hashes them before inserting. Empty passwords are refused, and the Backoffice requires at least 8 characters.

### 2.3 How verification works

`verify_password(plain, stored)` → `PasswordHasher().verify(stored, plain)`:

1. Parse the stored string to get the variant, the parameters and the **salt**.
2. Hash the submitted password again with that same salt and those same parameters.
3. Compare the result with the stored hash in **constant time**, so timing doesn't leak how many bytes matched.
4. A match returns True. A mismatch or a malformed hash returns False, never an exception.

**Upgrading old hashes.** The parameters travel inside each hash, so if we raise them later, old hashes still verify. After a successful login, `needs_rehash` compares the stored parameters with the current ones. If they're weaker, the password (which we only know at that moment) is hashed again and saved. A test covers this with a deliberately weak hash (`m=8192, t=1`).

### 2.4 Why a plain SHA-256 isn't enough

SHA-256 is a good **general-purpose** hash: built to be fast, deterministic, and cheap on hardware. Each of those is a weakness for passwords:

1. **It's fast, which helps the attacker.** Someone who steals the `users` table guesses offline, as fast as their hardware allows. Python on one laptop core computed about **1.9 million** SHA-256 hashes per second in our measurement. GPUs reach **billions** per second, enough to try every common password and most 8-character combinations in minutes. Argon2id at ~40 ms and 64 MiB per guess allows about **25 guesses per second per core**, and the memory requirement stops a GPU from running thousands of guesses in parallel.
2. **It has no salt.** `sha256("password123")` is the same for every user and every system, so:
   - precomputed tables (rainbow tables) reverse common passwords instantly, and
   - users who share a password share a hash, so cracking one cracks them all.
   Argon2 builds a random salt into every hash, so the same password gives a different hash each time.
3. **It has no cost setting.** SHA-256 can't be made slower or more memory-hungry as hardware gets faster. Argon2's `m`, `t` and `p` can, and the parameters stored in each hash let old hashes be upgraded (§2.3).
4. **"Just add a salt" isn't enough either.** `sha256(salt + password)` fixes point 2 but not points 1 and 3: each salted guess is still nanoseconds. Password storage needs a deliberately **slow, memory-hard** function, which is what argon2, bcrypt and PBKDF2 are for. Of those three, argon2id is the only one that's memory-hard: PBKDF2 can be slowed down but runs cheaply on GPUs, and bcrypt only uses 4 KiB of memory.

---

## 3. Role-based authorization

### 3.1 Rules

| Action | Admin | Branch user (common) | Anonymous |
| --- | --- | --- | --- |
| Log in / log out | ✅ | ✅ | ✅ (log in) |
| List / create / modify / delete users (`/admin/*`) | ✅ | ❌ 403 | → `/login` |
| Add / remove / consult / list stock (`/stock*`) | ❌ 403 | ✅ **own branch only** | → `/login` |

### 3.2 Where it's enforced (backend, not the UI)

The interface hides links the user can't use, but that's only for convenience. Every rule holds even for a request crafted by hand (curl, a modified form), because it's checked on the server, in layers:

| Layer | What it checks | Code |
| --- | --- | --- |
| 1. Router guard | Every `/admin` route depends on `require_admin`, every `/stock` route on `require_common`. Declared **once per router**, so a new route in that router is guarded automatically. Failures return 403 | `deps.require_admin`, `deps.require_common`, `routes/admin.py`, `routes/stock.py` |
| 2. Service checks | `stock_service.branch_of(user)` refuses anyone who isn't an active common user, and returns **their own** `branch_id`. `user_service._require_admin(actor)` refuses any caller of create/update/delete who isn't the active admin. These hold even if a future route or script forgets layer 1 | `services/stock_service.py`, `services/user_service.py` |
| 3. Database | A CHECK constraint makes a common user have exactly one branch and the admin none. A partial unique index allows only one admin. CHECK `quantity >= 0` | Task 1 migration |

**"Only their own branch"** comes from where the branch is read, not from a check that could be forgotten. Stock routes never read a branch from the URL or the form; the service takes it from the logged-in user. A crafted `branch_id` field in a POST is simply ignored, and a test proves it.

### 3.3 Proof

`backoffice/tests/test_web.py` builds its authorization tests from **the app's own route list** (its OpenAPI schema):

- `test_every_route_is_classified`: every route must be public (`/login`, `/logout`), the home redirect, or under `/admin` or `/stock`. A new top-level route fails this test until someone decides how it's protected.
- `test_anonymous_is_sent_to_login_everywhere`: 10 routes (GET and POST) → redirect to `/login`.
- `test_admin_is_forbidden_on_every_stock_route`: 3 routes → 403.
- `test_branch_user_is_forbidden_on_every_admin_route`: 6 routes → 403.

**Checking that these tests catch something:** we temporarily removed `require_admin` from the admin router. All 6 branch-user tests failed. The data stayed unchanged, though, because layer 2 (`_require_admin`) still refused the changes.

Other tests cover:
- the crafted `branch_id` being ignored,
- a branch user not seeing another branch's stock,
- deleted users at login and mid-session,
- a password reset ending sessions,
- the hash upgrade,
- CSRF, and
- the service layer refusing a non-admin actor.

On the live stack (PostgreSQL 16, the real Product API), the same rules held through HTTP. The admin got 403 on `/stock`, a branch user got 403 on `/admin/users`, and a soft-deleted user's open session ended on their next click.

---

## 4. Code map

| File | Role |
| --- | --- |
| `app/security.py` | `hash_password`, `verify_password`, `needs_rehash` (argon2id) |
| `app/services/user_service.py` | `authenticate`, user management with the `_require_admin` check |
| `app/services/stock_service.py` | `branch_of` and the stock rules from Task 1 |
| `app/deps.py` | Session start and re-check, `require_user` / `require_admin` / `require_common`, CSRF |
| `app/main.py` | Session middleware configuration, the login redirect, 403 pages |
| `app/routes/auth.py` | `/login`, `/logout`, `/` |
| `app/routes/admin.py`, `app/routes/stock.py` | The protected pages (user management and stock) |

## 5. Limitations and next steps

- **No login rate limiting.** argon2's cost slows online guessing a little, but a lockout or throttle per username and IP would be the next hardening step.
- **Signed cookies can't be revoked individually** (§1.2 trade-off).
- **Run behind HTTPS** in any real deployment, and set `SESSION_HTTPS_ONLY=true`.
