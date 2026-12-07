# Final Presentation

Dec 7, 2026 · @Daniel Garcia

- **Slides:** [HBntory final presentation](https://claude.ai/artifact/SHaka5aWrtMHSvMUBBd1xW): 10 main slides, then a 10-slide appendix for questions, with timed speaker notes. Present it from the page, or export it from the Share menu as PowerPoint or PDF. **Share it** with the evaluators before the session; it's private until then.
- **Q&A preparation:** [docs/09-qa-preparation.md](09-qa-preparation.md)
- **Recorded demo (backup):** [`docs/demo/hbntory-demo.webm`](demo/hbntory-demo.webm), 1 min 42 s, captioned.

Format: **10 minutes of presentation and live demo**, then **5 minutes of questions**.

## 1. Run sheet

| # | Slide | Time | Message (what the evaluator should remember) |
| --- | --- | --- | --- |
| 1 | Cover | 0:15 | A Backoffice for staff, and a public AI that answers only from live data |
| 2 | Two sides, one source of truth | 0:40 | Who uses what. **Product data is never stored**, only SKU + quantity |
| 3 | Seven containers | 1:00 | **Architecture**: public side, tool layer, internal side; one `docker compose up` |
| 4 | Each service has one job | 0:50 | **The role of each component**; only the Backoffice writes; the AI reaches data only through MCP |
| 5 | Data flow 1: a branch user adds stock | 0:45 | **Write path**: guard → service (the branch from the session, the SKU checked live) → DB constraints |
| 6 | Data flow 2: a public question | 1:15 | **Read path**: nginx → agent ⇄ LLM ⇄ MCP tools → API / read-only DB → grounding check → page |
| 7 | What we chose, why, and the cost | 1:15 | **Technical decisions**: explain 3 (own MCP + read-only role, SKU only, the model chosen by measuring) |
| 8 | Live demo | 4:00 | The five required flows (§2) |
| 9 | What we'd improve next | 0:30 | **Improvements**: streaming, scaling the stateless services, an audit trail, login throttling |
| 10 | Questions? | — | Q&A: jump to the appendix slides as needed |
| | **Total** | **≈ 10:30** | Trim slide 7 to two decisions if the demo runs long |

**Data flow** is covered three times on purpose: drawn (slides 5–6), live (demo steps 3 and 5, narrated while the AI loads), and on screen (the "How this was answered" panel shows the actual tool calls).

**If the team has more than one member** (the brief asks everyone to take part), a natural split is: person A on slides 1–4 (overview and architecture), person B on slides 5–7 (data flows and decisions), person C on the demo, everyone on Q&A, each answering about the part they built.

## 2. Live demo (4 minutes)

**Before the session:**
- `docker compose up -d` and wait about 20 s.
- Optionally run `python integration/check_system.py --no-outage` to confirm the stack is healthy.
- Keep `AI_DEBUG=true` in `.env` so the tool-call panel can be shown.
- Open two tabs, **:8000** (Backoffice) and **:8080** (Client Web), plus a terminal.
- Ask one warm-up question on :8080 so the first live answer isn't the slowest.
- Check that `HB-DCK-3001` (USB-C Teaching Dock) has **0** units. If an earlier rehearsal left some, remove them as `mty_clerk`.
- Pick a **new** username for step 2. Deleted users keep their name, and `demo_clerk` is already taken by the recording.

| Required item | Do | Expected on screen | Say (data flow / decision) |
| --- | --- | --- | --- |
| **Backoffice authentication** (0:30) | :8000 → log in as `admin` with a wrong password, then the right one | "Invalid username or password." → the Users page | "argon2id; the same message and timing for a bad user or a bad password; a signed session cookie re-checked on every request." |
| **User management by the admin** (1:00) | **New user** → e.g. `demo_clerk2`, 8+ character password, **CDMX-01** → Create. Open `/stock` → **403**. Back to Users → **Delete** the new user | "User 'demo_clerk2' created in CDMX Reforma." · "Only branch users can manage stock." · gone from the list (row kept) | "Authorization is on the server in 3 layers, not hidden buttons. Soft delete: the row stays, the login stops at once." |
| **Stock management by a branch user** (1:00) | Log out → `mty_clerk` → **Product catalog** → search `dock` → `5` → **Add**. **My branch stock** → Remove `HB-DCK-3001` × `99` | The banner "You are operating on MTY-01" · "Added 5 unit(s) of HB-DCK-3001 to MTY-01. 5 in stock now." · "Cannot remove 99 unit(s)…: only 5 available." | "This is data flow 1: the branch comes from the session; the SKU was checked live against the Product API; a row lock and CHECK keep stock from going negative." |
| **Product query through the Client** (0:40) | :8080 → "How much is the Holberton Student Laptop 14?" | "…(HB-LAP-1001)… $799.00 USD…" | While it loads (about 10 s): "This is data flow 2. The agent is calling `list_products`, then `get_product`, over MCP, to the Product API." |
| **AI answer using product + stock** (0:50) | :8080 → "Which branches have the USB-C Teaching Dock?" → open **How this was answered** | "Monterrey Centro (MTY-01): 5 units" + `list_products` → `get_product_stock` | "These are the 5 units we just added, read through the MCP server with a read-only DB role. Every tool call is logged with a request id." |

**Extras, only if time remains:**
- "I need 15 Holberton Student Laptop 14 and 1 HD webcam. Where can I get them?" → the two-branch plan.
- `docker compose stop external-products-api`, then a price question → "Product information is unavailable right now." Then `docker compose start external-products-api`.

**If something fails live:**
- **AI slow or rate-limited** (10 questions a minute): keep narrating the flow, or wait about 10 s.
- **"The assistant is unavailable":** run `docker compose logs ai-service`, which shows the provider's error, then play the recording.
- **Anything else:** play `docs/demo/hbntory-demo.webm`. It covers all five items.

**Afterwards:** as `mty_clerk`, remove the 5 docks so the next run starts the same.

## 3. Recorded demo

`docs/demo/hbntory-demo.webm` (1:42, captioned) covers all five required items. It shows the admin creating and soft-deleting a user, and getting 403 on stock. It shows `mty_clerk` adding 5 docks from the catalog and the over-removal being refused. Then the public AI finds those 5 units (with the tool-call panel open), the two-branch shopping list, and the "unavailable" answer with the Product API stopped. It was recorded on Dec 7, 2026 from the running stack with Playwright driving Chrome; every answer in it is live from Gemini through the MCP tools.
