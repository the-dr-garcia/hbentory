# Task 6 — Client Web Interface

Dec 7, 2026 · @Daniel Garcia

## Summary

- **A public page at http://localhost:8080**, with no login. It has a text input, an **Ask** button, clickable example questions, and a response area. It's laid out as a **search interface**: one question, one answer.
- **Connection over REST** (decision D2): the page `POST`s to `/api/ask` on its own origin, and **nginx proxies** it to the AI Query Service, so there's no CORS and the AI service's port isn't needed by the browser.
- **Feedback:**
  - While waiting: a spinner, a seconds counter, a note that "answers usually take 10–20 seconds", and the button disabled.
  - On failure: a specific, readable message (an empty question, too long, too many requests, the service unavailable, a timeout, no connection) with a reference id when there is one.
- **Hardened:** answers are escaped before formatting, there's a strict Content-Security-Policy, nginx exposes only the two API routes, and a **rate limit of 10 questions a minute per IP** protects the free LLM quota.
- **Validated** in Chrome with realistic questions of each type the brief lists, plus failure cases. Two real bugs were found and fixed (§4). There are also 16 unit tests (`node --test`).

---

## 1. The page

| Waiting | Answer | Service down | Phone, dark theme |
| --- | --- | --- | --- |
| ![Loading state](images/client-loading.png) | ![Answer](images/client-answer.png) | ![Error](images/client-error.png) | ![Phone](images/client-phone-dark.png) |

| Part | Behavior |
| --- | --- |
| Input | One line, 500 characters maximum, with a live counter (it turns red at the limit). Enter submits. It's focused on load |
| **Ask** button | Becomes "Asking…" and is disabled while a question is in flight, so double submits are impossible |
| Example questions | One per supported question type, loaded from `GET /api/question-types`, with a built-in list if that fails. Clicking one asks it right away |
| Response area | Echoes "You asked: …", then shows the loading state, the answer, or an error. It's an `aria-live` region, so screen readers announce the result |
| Answer formatting | The assistant answers in light Markdown (bold, lists, code). `render.js` **escapes everything first** and only then adds `<strong>`, `<code>` and list tags, so nothing in an answer can become HTML or script |
| Debug | When the AI service runs with `AI_DEBUG=true`, a collapsed "How this was answered" lists the tool calls. It's hidden otherwise |
| Footer | Explains that answers come from the live catalog and stock, and that the assistant says when something can't be checked |

**Why a search interface and not a chat:** the AI service answers each question on its own (no history). A chat layout would suggest that follow-ups like "and how much is it?" are understood, and they aren't. The hint under the input says so too: *"Each question is answered on its own."*

It works at phone width (the input and button stack) and follows the system's light or dark theme.

## 2. Connection to the AI Query Service

```mermaid
flowchart LR
    B[Browser] -- "GET / (static files)" --> N[nginx :8080]
    B -- "POST /api/ask {question}" --> N
    N -- "proxy (rate-limited)" --> AI[ai-service:8001]
    AI -- "{answer, request_id}" --> N --> B
```

`public/api.js`:

1. Trims the question and rejects an empty one or one over 500 characters **before** sending anything.
2. `POST /api/ask` with `{"question": "..."}`, with an `AbortController` that gives up after **120 s**.
3. Maps every outcome to a message:

| Outcome | What the user sees |
| --- | --- |
| 200 with `answer` | The answer |
| 422 (from the service) | Its own message, e.g. "Please type a question." |
| 503 (from the service) | Its own message, e.g. "The assistant is unavailable right now…" or "Product and stock information is unavailable right now…" |
| 429 (nginx rate limit) | "You're asking too quickly. Please wait a few seconds and try again." |
| 502 / 504 or a non-JSON body (AI service down) | "The assistant is unavailable right now. Please try again in a few minutes." |
| Network failure | "Can't reach the assistant. Check your connection and try again." |
| No answer after 120 s | "The assistant took too long to answer. Please try again." |

Answers that say data is unavailable or out of scope come back as normal 200 answers, so they're shown as answers. That's the AI service's grounded wording (docs/05).

### nginx (`client_web/nginx.conf`)

| Setting | Why |
| --- | --- |
| `location = /api/ask` and `= /api/question-types` proxied; any other `/api/*` → 404 | Only what the page needs is public. The AI service's `/docs` and OpenAPI schema aren't reachable through port 8080 |
| `limit_req` 10 per minute per IP, burst 5 → **429** | Protects the free-tier LLM quota (a limitation noted in docs/05) |
| `client_max_body_size 4k` | A question is at most 500 characters |
| `proxy_connect_timeout 5s`, `proxy_read_timeout 130s` | A stopped AI service fails in about 3 s instead of hanging (§4). Slow answers still have time |
| `resolver 127.0.0.11` with a variable upstream | nginx starts even if the AI service is down, and reports 502 instead of crashing |
| `Content-Security-Policy: default-src 'self'; script-src 'self'; …; frame-ancestors 'none'`, plus `nosniff` and `no-referrer` | No inline or third-party scripts can run, and the page can't be framed |

## 3. Validation with realistic questions

These ran in Chrome (Playwright driving the installed browser) against the full compose stack with Gemini, on Dec 7, 2026:

| Brief's category | Question typed | Time | Answer shown |
| --- | --- | --- | --- |
| Product details | What is the Holberton Student Laptop 14 and how much does it cost? | 10.0 s | "The Holberton Student Laptop 14 (HB-LAP-1001) is a portable, Linux-ready student laptop from Holberton. It costs $799.00 USD." |
| Branch availability | What products does the Monterrey branch have in stock? | 4.4 s | The 5 products with SKUs and units (10, 14, 7, 12, 4) and the branch address |
| Product availability across branches | Which branches have the 27 inch lab monitor, and how many? | 11.0 s | "Guadalajara Chapultepec (GDL-01): 6 units · Monterrey Centro (MTY-01): 7 units" |
| Shopping-list recommendation | I need 2 USB drives 64GB and 1 27 inch lab monitor. Which branch should I go to? | 9.0 s | "You can get both items at Guadalajara Chapultepec (GDL-01), located at Av. Chapultepec 80…" |
| Example chip | (clicked "How much is the Holberton Student Laptop 14?") | — | "…(HB-LAP-1001) is priced at $799.00 USD." |
| Empty question | (spaces only) | instant | "Please type a question first." (no request sent) |
| AI service stopped | Which branches have the mechanical keyboard? | 3.4 s | "The assistant is unavailable right now. Please try again in a few minutes." The spinner is gone and the button is enabled again |

Every number matches the stock in the database. Also checked:
- the security headers are present,
- `/api/docs` and `/api/openapi.json` return 404 through nginx,
- 8 rapid requests → 5 allowed, then 429,
- the phone layout in dark mode.

There were no console errors.

## 4. Bugs found by testing (fixed)

1. **The loading spinner never disappeared.** `.loading { display: flex }` overrode the browser's `[hidden] { display: none }`, so hiding it did nothing. The answer appeared under a permanent "Checking…". Fixed with a global `[hidden] { display: none !important; }`. Found by the browser test, not by the unit tests.
2. **A stopped AI service made the page wait over 60 s.** nginx kept trying to reach the stopped container's IP until its default 60 s connect timeout. Fixed with `proxy_connect_timeout 5s`; the error now shows in about 3 s. The page also treats a body-less 504 as "unavailable" rather than "too slow".

## 5. Unit tests (`node --test tests/`, 16)

- **Renderer:** HTML and script in an answer stay text (`<img onerror>`, `<script>`, tags inside bold); bold, code, bullets, numbered lists, paragraphs and headings.
- **API client:** the trimmed question sent as JSON; debug tool calls passed through; empty or too-long questions never sent; 503 and 422 messages from the service; 429; a 502 HTML page; a 504; a network failure; a 200 without an answer; the client-side timeout; examples loaded or falling back.

## 6. Example questions

They're listed in the root [README](../README.md#example-questions).
