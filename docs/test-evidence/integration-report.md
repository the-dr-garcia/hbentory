# Integration report

Run on 2026-12-07 16:44 against the running compose stack with `python integration/check_system.py` (41 s).

**19 passed, 0 failed, 0 skipped.**

| | Group | Check | Result |
| --- | --- | --- | --- |
| ✅ | Flow | Product API is running | /health → {'status': 'ok', 'products': 40, 'suppliers': 5} |
| ✅ | Flow | Backoffice database is initialized | migrations + seed applied: branches ['CDMX-01', 'GDL-01', 'MTY-01']; seeded users can log in (next check) |
| ✅ | Flow | Backoffice users can authenticate | admin → /admin/users, mty_clerk → /stock, wrong password → 401 |
| ✅ | Flow | Product MCP Server can access product data | get_product → Holberton Student Laptop 14 799.0 USD (same as the Product API); get_product_stock → 7 units in 2 branches |
| ✅ | Scenario | Common user adds valid stock | mty_clerk added 3 × HB-SSD-7101: 4 → 7 |
| ✅ | Scenario | Common user removes valid stock | mty_clerk removed 3 × HB-SSD-7101: 7 → 4 |
| ✅ | Scenario | Common user cannot remove more stock than available | tried to remove 5 of 4: refused, quantity still 4 |
| ✅ | Scenario | Common user cannot operate on another branch | POST /stock/add with branch_id of CDMX-01: CDMX-01 unchanged (0 → 0), the unit went to MTY-01 (4 → 5); /admin/users → 403 |
| ✅ | Scenario | Admin cannot manage stock | admin GET /stock → 403, POST /stock/add → 403; stock unchanged (4 → 4) |
| ✅ | Scenario | Admin can create a common user | created it_c99ca9 in CDMX-01; they logged in and landed on CDMX-01 stock |
| ✅ | Scenario | Admin can soft-delete a user | it_c99ca9 is hidden from the active list and shown as 'Deleted' with show_deleted (row kept) |
| ✅ | Scenario | Deleted user cannot log in | login → 401 'Invalid username or password.'; their open session → redirected to /login |
| ✅ | Scenario | Product details are obtained from the external API | Backoffice shows 'External SSD 1TB' at 99.99 USD for HB-SSD-7101, exactly as the Product API returns; the DB stores only product_sku and quantity |
| ✅ | Scenario | (cleanup) no net stock change | HB-SSD-7101 in MTY-01: 4 at start, 4 at end |
| ✅ | Scenario | AI can answer where a product is available | expected (from the DB via MCP): CDMX-01 4, MTY-01 10 |
| ✅ | Scenario | AI can answer what products are available in a branch | expected 5 products: HB-DEV-1111 ×3, HB-KBD-4102 ×9, HB-MON-2101 ×6, HB-SSD-7102 ×2, HB-USB-7201 ×20 |
| ✅ | Scenario | AI gives a clear response for unknown products | unknown SKU and unknown product name: both answered as not existing, with no invented details |
| ✅ | Scenario | AI gives a clear response when information is unavailable | Product API container stopped during the question, then restarted |
| ✅ | Flow | Client Web Interface can display answers | typed a question in Chrome; the page showed the answer (229 chars) |

## Evidence

**Common user adds valid stock**

> Added 3 unit(s) of HB-SSD-7101 to MTY-01. 7 in stock now.

**Common user removes valid stock**

> Removed 3 unit(s) of HB-SSD-7101 from MTY-01. 4 in stock now.

**Common user cannot remove more stock than available**

> Cannot remove 5 unit(s) of HB-SSD-7101: only 4 available.

**Admin can create a common user**

> User 'it_c99ca9' created in CDMX Reforma.

**AI can answer where a product is available**

> Answer: The Mechanical Keyboard EN (HB-KBD-4101) is available at the following branches:
> 
> - **CDMX Reforma (CDMX-01)**: 4 units
> - **Monterrey Centro (MTY-01)**: 10 units

**AI can answer what products are available in a branch**

> Answer: Here are the products available in the Guadalajara Chapultepec branch:
> 
> * Single Board Computer Kit (HB-DEV-1111): 3 units
> * Compact Keyboard ES (HB-KBD-4102): 9 units
> * 27 inch Lab Monitor (HB-MON-2101): 6 units
> * External SSD 2TB (HB-SSD-7102): 2 units
> * USB Drive 64GB (HB-USB-7201): 20 units

**AI gives a clear response for unknown products**

> HB-ZZZ-9999 → That product does not exist.
> flying cars → No matching product is in the catalog.

**AI gives a clear response when information is unavailable**

> Answer: Product information is unavailable right now.

**Client Web Interface can display answers**

> Answer shown: Here are HBntory's branches:
> 
> CDMX Reforma (Code: CDMX-01) – Paseo de la Reforma 250, CDMX
> Guadalajara Chapultepec (Code: GDL-01) – Av. Chapultepec 80, Guadalajara
> Monterrey Centro (Code: MTY-01) – Av. Constitucion 100, Monterrey
> Screenshot: docs/test-evidence/client-web-answer.png

