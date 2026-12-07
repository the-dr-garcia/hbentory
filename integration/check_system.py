"""End-to-end check of the running HBntory stack: the complete flow and the critical scenarios.

Run from the repo root, with the stack up (docker compose up --build -d):

    pip install -r integration/requirements.txt
    python integration/check_system.py                      # writes docs/test-evidence/integration-report.md
    python integration/check_system.py --no-outage          # skip stopping the Product API
    python integration/check_system.py --project hbntory    # compose project to stop/start for the outage check

It talks to the services exactly as users and clients do (HTTP forms, MCP over
Streamable HTTP, the public page's /api/ask), reads passwords from .env, and
leaves no net stock change. The one user it creates is soft-deleted at the end,
like any deleted user.
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import html
import json
import re
import secrets
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from mcp import Client

ROOT = Path(__file__).resolve().parent.parent
BACKOFFICE = "http://localhost:8000"
PRODUCT_API = "http://localhost:5001"
MCP_URL = "http://localhost:8002/mcp"
CLIENT_WEB = "http://localhost:8080"
STOCK_SKU = "HB-SSD-7101"          # used for add/remove scenarios (net change: zero)
AVAILABILITY_SKU = "HB-KBD-4101"   # "where is it available" question
INVENTORY_BRANCH = "GDL-01"        # "what does this branch have" question


# ---------------------------------------------------------------- reporting
@dataclass
class Result:
    group: str
    name: str
    ok: bool | None  # None = skipped
    detail: str
    evidence: list[str] = field(default_factory=list)


RESULTS: list[Result] = []


def record(group: str, name: str, ok: bool | None, detail: str, evidence: list[str] | None = None) -> bool:
    RESULTS.append(Result(group, name, ok, detail, evidence or []))
    mark = {True: "PASS", False: "FAIL", None: "SKIP"}[ok]
    print(f"[{mark}] {group} · {name}: {detail}")
    return bool(ok)


def check(group: str, name: str):
    """Decorator: run a check, turning unexpected exceptions into a FAIL with the reason."""
    def wrap(fn):
        def run(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001 - a check must never stop the run
                return record(group, name, False, f"error: {type(exc).__name__}: {exc}")
        return run
    return wrap


# ---------------------------------------------------------------- helpers
def read_env(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


class Backoffice:
    """A browser-like session: CSRF tokens from the pages, forms posted, redirects inspected."""

    def __init__(self):
        self.http = httpx.Client(base_url=BACKOFFICE, follow_redirects=False, timeout=30)

    def token(self, page: str) -> str:
        return re.search(r'name="csrf_token" value="([^"]+)"', self.http.get(page).text).group(1)

    def login(self, username: str, password: str) -> httpx.Response:
        return self.http.post("/login", data={"username": username, "password": password,
                                              "csrf_token": self.token("/login")})

    def post(self, url: str, data: dict, page: str) -> httpx.Response:
        return self.http.post(url, data={**data, "csrf_token": self.token(page)})

    def get(self, url: str) -> httpx.Response:
        return self.http.get(url)

    def quantity(self, sku: str) -> int:
        page = self.http.get("/stock", params={"sku": sku}).text
        return int(re.search(r"<strong>(\d+)</strong> unit", page).group(1))

    def flashes(self, page: str = "/stock") -> list[str]:
        found = re.findall(r'<p class="alert[^"]*"[^>]*>(.*?)</p>', self.http.get(page).text, re.S)
        return [html.unescape(re.sub(r"<[^>]+>", "", m)) for m in found]


def mcp_call(tool: str, args: dict) -> dict:
    async def run():
        async with Client(MCP_URL) as client:
            result = await client.call_tool(tool, args)
            if result.is_error:
                raise RuntimeError(result.content[0].text)
            return result.structured_content
    return asyncio.run(run())


def ask(question: str, base: str = CLIENT_WEB) -> tuple[int, str]:
    """Ask through the public page's endpoint (nginx -> AI service); waits out the rate limit."""
    for _ in range(5):
        response = httpx.post(f"{base}/api/ask", json={"question": question}, timeout=150)
        if response.status_code != 429:
            return response.status_code, response.json().get("answer", "")
        time.sleep(10)
    return 429, ""


def compose(project: str | None, *args: str) -> None:
    cmd = ["docker", "compose"] + (["-p", project] if project else []) + list(args)
    subprocess.run(cmd, cwd=ROOT, check=True, capture_output=True)


def wait_for(url: str, seconds: int = 60) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            if httpx.get(url, timeout=3).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(1)
    return False


# ---------------------------------------------------------------- 1. integration flow
FLOW = "Flow"


@check(FLOW, "Product API is running")
def flow_product_api():
    health = httpx.get(f"{PRODUCT_API}/health", timeout=10).json()
    return record(FLOW, "Product API is running", health.get("status") == "ok",
                  f"/health → {health}")


@check(FLOW, "Backoffice database is initialized")
def flow_database():
    branches = mcp_call("list_branches", {})["branches"]
    codes = [b["code"] for b in branches]
    ok = {"MTY-01", "CDMX-01", "GDL-01"} <= set(codes)
    return record(FLOW, "Backoffice database is initialized", ok,
                  f"migrations + seed applied: branches {codes}; seeded users can log in (next check)")


@check(FLOW, "Backoffice users can authenticate")
def flow_auth(env):
    admin, clerk = Backoffice(), Backoffice()
    a = admin.login(env["ADMIN_USERNAME"], env["ADMIN_PASSWORD"])
    c = clerk.login("mty_clerk", env["DEMO_USER_PASSWORD"])
    bad = Backoffice().login("mty_clerk", "wrong-password")
    ok = (a.status_code, a.headers.get("location"), c.status_code, c.headers.get("location"), bad.status_code) == \
         (303, "/admin/users", 303, "/stock", 401)
    return record(FLOW, "Backoffice users can authenticate", ok,
                  f"admin → {a.headers.get('location')}, mty_clerk → {c.headers.get('location')}, wrong password → {bad.status_code}")


@check(FLOW, "Product MCP Server can access product data")
def flow_mcp():
    via_mcp = mcp_call("get_product", {"sku": "HB-LAP-1001"})
    via_api = httpx.get(f"{PRODUCT_API}/api/v1/products/HB-LAP-1001", timeout=10).json()
    stock = mcp_call("get_product_stock", {"sku": "HB-LAP-1001"})
    ok = via_mcp["name"] == via_api["name"] and via_mcp["unit_price"] == via_api["unit_price"] and stock["total_quantity"] >= 0
    return record(FLOW, "Product MCP Server can access product data", ok,
                  f"get_product → {via_mcp['name']} {via_mcp['unit_price']} {via_mcp['currency']} (same as the Product API); "
                  f"get_product_stock → {stock['total_quantity']} units in {len(stock['branches'])} branches")


@check(FLOW, "Client Web Interface can display answers")
def flow_client_web(screenshot: Path):
    page = httpx.get(CLIENT_WEB, timeout=10)
    has_form = all(s in page.text for s in ('id="question"', 'id="ask-button"', 'id="answer"'))
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return record(FLOW, "Client Web Interface can display answers", has_form and None,
                      "page served with input, button and answer area; browser check skipped (pip install playwright)")
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="chrome")
        except Exception:
            browser = pw.chromium.launch()
        tab = browser.new_page(viewport={"width": 1000, "height": 760})
        tab.goto(CLIENT_WEB)
        tab.fill("#question", "Where are your branches?")
        tab.click("#ask-button")
        tab.wait_for_selector("#loading", state="hidden", timeout=150_000)
        shown = tab.locator("#answer").inner_text() if tab.locator("#answer").is_visible() else ""
        error = tab.locator("#error").inner_text() if tab.locator("#error").is_visible() else ""
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        tab.screenshot(path=str(screenshot), full_page=True)
        browser.close()
    ok = has_form and bool(shown) and all(code in shown or name in shown for code, name in
                                          [("MTY-01", "Monterrey"), ("CDMX-01", "CDMX"), ("GDL-01", "Guadalajara")])
    return record(FLOW, "Client Web Interface can display answers", ok,
                  f"typed a question in Chrome; the page showed the answer ({len(shown)} chars){' — error: ' + error if error else ''}",
                  [f"Answer shown: {shown.strip()}", f"Screenshot: {screenshot.relative_to(ROOT).as_posix()}"])


# ---------------------------------------------------------------- 2. critical scenarios
SC = "Scenario"


def scenarios_backoffice(env):
    admin, clerk = Backoffice(), Backoffice()
    admin.login(env["ADMIN_USERNAME"], env["ADMIN_PASSWORD"])
    clerk.login("mty_clerk", env["DEMO_USER_PASSWORD"])
    branch_ids = dict((code, int(i)) for i, code in re.findall(r'<option value="(\d+)" ?>([A-Z]+-\d+) ·', admin.get("/admin/users/new").text))
    start = clerk.quantity(STOCK_SKU)

    @check(SC, "Common user adds valid stock")
    def adds():
        clerk.post("/stock/add", {"sku": STOCK_SKU, "quantity": "3"}, "/stock")
        message = clerk.flashes()
        after = clerk.quantity(STOCK_SKU)
        return record(SC, "Common user adds valid stock", after == start + 3,
                      f"mty_clerk added 3 × {STOCK_SKU}: {start} → {after}", message)

    @check(SC, "Common user removes valid stock")
    def removes():
        before = clerk.quantity(STOCK_SKU)
        clerk.post("/stock/remove", {"sku": STOCK_SKU, "quantity": "3"}, "/stock")
        message = clerk.flashes()
        after = clerk.quantity(STOCK_SKU)
        return record(SC, "Common user removes valid stock", after == before - 3,
                      f"mty_clerk removed 3 × {STOCK_SKU}: {before} → {after}", message)

    @check(SC, "Common user cannot remove more stock than available")
    def over_remove():
        before = clerk.quantity(STOCK_SKU)
        clerk.post("/stock/remove", {"sku": STOCK_SKU, "quantity": str(before + 1)}, "/stock")
        message = clerk.flashes()
        after = clerk.quantity(STOCK_SKU)
        ok = after == before and any("available" in m for m in message)
        return record(SC, "Common user cannot remove more stock than available", ok,
                      f"tried to remove {before + 1} of {before}: refused, quantity still {after}", message)

    @check(SC, "Common user cannot operate on another branch")
    def other_branch():
        other_before = {b["branch"]: b["quantity"] for b in mcp_call("get_product_stock", {"sku": STOCK_SKU})["branches"]}
        own_before = clerk.quantity(STOCK_SKU)
        # A crafted form naming another branch: the server ignores it and uses the user's own branch.
        clerk.post("/stock/add", {"sku": STOCK_SKU, "quantity": "1", "branch_id": str(branch_ids["CDMX-01"])}, "/stock")
        other_after = {b["branch"]: b["quantity"] for b in mcp_call("get_product_stock", {"sku": STOCK_SKU})["branches"]}
        own_after = clerk.quantity(STOCK_SKU)
        clerk.post("/stock/remove", {"sku": STOCK_SKU, "quantity": "1"}, "/stock")  # restore
        admin_pages = clerk.get("/admin/users").status_code
        ok = (other_after.get("CDMX-01", 0) == other_before.get("CDMX-01", 0)
              and own_after == own_before + 1 and admin_pages == 403)
        return record(SC, "Common user cannot operate on another branch", ok,
                      f"POST /stock/add with branch_id of CDMX-01: CDMX-01 unchanged ({other_before.get('CDMX-01', 0)} → "
                      f"{other_after.get('CDMX-01', 0)}), the unit went to MTY-01 ({own_before} → {own_after}); "
                      f"/admin/users → {admin_pages}")

    @check(SC, "Admin cannot manage stock")
    def admin_stock():
        before = clerk.quantity(STOCK_SKU)
        page = admin.get("/stock").status_code
        post = admin.post("/stock/add", {"sku": STOCK_SKU, "quantity": "5"}, "/admin/users").status_code
        after = clerk.quantity(STOCK_SKU)
        return record(SC, "Admin cannot manage stock", page == 403 and post == 403 and after == before,
                      f"admin GET /stock → {page}, POST /stock/add → {post}; stock unchanged ({before} → {after})")

    username = f"it_{secrets.token_hex(3)}"
    password = secrets.token_urlsafe(12)
    new_user = Backoffice()

    @check(SC, "Admin can create a common user")
    def create_user():
        r = admin.post("/admin/users/new", {"username": username, "password": password,
                                            "branch_id": str(branch_ids["CDMX-01"])}, "/admin/users/new")
        login = new_user.login(username, password)
        page = new_user.get("/stock").text
        ok = r.status_code == 303 and login.headers.get("location") == "/stock" and "CDMX-01 · CDMX Reforma" in page
        return record(SC, "Admin can create a common user", ok,
                      f"created {username} in CDMX-01; they logged in and landed on CDMX-01 stock", admin.flashes("/admin/users"))

    @check(SC, "Admin can soft-delete a user")
    def soft_delete():
        listing = admin.get("/admin/users").text
        user_id = re.search(rf'/admin/users/(\d+)/delete"\s*onsubmit="return confirm\(\'Delete {username}\?', listing).group(1)
        admin.post(f"/admin/users/{user_id}/delete", {}, "/admin/users")
        active = admin.get("/admin/users").text
        everyone = admin.get("/admin/users?show_deleted=true").text
        ok = f"<td>{username}</td>" not in active and f"<td>{username}</td>" in everyone and "Deleted" in everyone
        return record(SC, "Admin can soft-delete a user", ok,
                      f"{username} is hidden from the active list and shown as 'Deleted' with show_deleted (row kept)")

    @check(SC, "Deleted user cannot log in")
    def deleted_login():
        old_session = new_user.get("/stock")
        fresh = Backoffice().login(username, password)
        ok = old_session.status_code == 303 and old_session.headers.get("location") == "/login" and fresh.status_code == 401
        return record(SC, "Deleted user cannot log in", ok,
                      f"login → {fresh.status_code} 'Invalid username or password.'; their open session → redirected to /login")

    @check(SC, "Product details are obtained from the external API")
    def product_details():
        api = httpx.get(f"{PRODUCT_API}/api/v1/products/{STOCK_SKU}", timeout=10).json()
        page = clerk.get("/stock").text
        shown = f"{api['unit_price']:.2f} {api['currency']}"
        ok = api["name"] in page and shown in page
        return record(SC, "Product details are obtained from the external API", ok,
                      f"Backoffice shows '{api['name']}' at {shown} for {STOCK_SKU}, exactly as the Product API returns; "
                      "the DB stores only product_sku and quantity")

    for fn in (adds, removes, over_remove, other_branch, admin_stock, create_user, soft_delete, deleted_login, product_details):
        fn()
    final = clerk.quantity(STOCK_SKU)
    record(SC, "(cleanup) no net stock change", final == start, f"{STOCK_SKU} in MTY-01: {start} at start, {final} at end")


def scenarios_ai(project: str | None, outage: bool):
    @check(SC, "AI can answer where a product is available")
    def availability():
        truth = mcp_call("get_product_stock", {"sku": AVAILABILITY_SKU})
        status, answer = ask(f"Which branches have the {truth['product_name']} in stock, and how many units?")
        expected = [(b["branch"], b["branch_name"], b["quantity"]) for b in truth["branches"]]
        ok = status == 200 and all((code in answer or name in answer) and str(qty) in answer for code, name, qty in expected)
        return record(SC, "AI can answer where a product is available", ok,
                      f"expected (from the DB via MCP): {', '.join(f'{c} {q}' for c, _, q in expected)}",
                      [f"Answer: {answer}"])

    @check(SC, "AI can answer what products are available in a branch")
    def inventory():
        truth = mcp_call("get_branch_stock", {"branch": INVENTORY_BRANCH})
        status, answer = ask(f"What products are available in the {truth['branch']['name']} branch?")
        ok = status == 200 and all((i["sku"] in answer or (i["name"] or "") in answer) and str(i["quantity"]) in answer
                                   for i in truth["items"])
        return record(SC, "AI can answer what products are available in a branch", ok,
                      f"expected {truth['product_count']} products: "
                      + ", ".join(f"{i['sku']} ×{i['quantity']}" for i in truth["items"]),
                      [f"Answer: {answer}"])

    @check(SC, "AI gives a clear response for unknown products")
    def unknown():
        status1, a1 = ask("Tell me about the product HB-ZZZ-9999.")
        status2, a2 = ask("Do you sell flying cars?")
        negative = re.compile(r"\b(not|doesn't|does not|don't|do not|no)\b", re.I)
        ok = all(s == 200 for s in (status1, status2)) and all(negative.search(a) and "$" not in a for a in (a1, a2))
        return record(SC, "AI gives a clear response for unknown products", ok,
                      "unknown SKU and unknown product name: both answered as not existing, with no invented details",
                      [f"HB-ZZZ-9999 → {a1}", f"flying cars → {a2}"])

    @check(SC, "AI gives a clear response when information is unavailable")
    def unavailable():
        if not outage:
            return record(SC, "AI gives a clear response when information is unavailable", None,
                          "skipped (--no-outage); covered by ai_service and product_mcp_server tests")
        compose(project, "stop", "external-products-api")
        try:
            time.sleep(3)
            status, answer = ask("How much is the Holberton Student Laptop 14?")
        finally:
            compose(project, "start", "external-products-api")
            wait_for(f"{PRODUCT_API}/health")
        ok = status == 200 and "unavailable" in answer.lower() and "$" not in answer
        return record(SC, "AI gives a clear response when information is unavailable", ok,
                      "Product API container stopped during the question, then restarted", [f"Answer: {answer}"])

    for fn in (availability, inventory, unknown, unavailable):
        fn()


# ---------------------------------------------------------------- report
def write_report(path: Path, started: float) -> None:
    passed = sum(r.ok is True for r in RESULTS)
    failed = sum(r.ok is False for r in RESULTS)
    skipped = sum(r.ok is None for r in RESULTS)
    lines = [
        "# Integration report",
        "",
        f"Run on {dt.datetime.now().strftime('%Y-%m-%d %H:%M')} against the running compose stack "
        f"with `python integration/check_system.py` ({time.time() - started:.0f} s).",
        "",
        f"**{passed} passed, {failed} failed, {skipped} skipped.**",
        "",
        "| | Group | Check | Result |",
        "| --- | --- | --- | --- |",
    ]
    for r in RESULTS:
        mark = {True: "✅", False: "❌", None: "⏭️"}[r.ok]
        lines.append(f"| {mark} | {r.group} | {r.name} | {r.detail.replace('|', '/')} |")
    lines += ["", "## Evidence", ""]
    for r in RESULTS:
        if r.evidence:
            lines.append(f"**{r.name}**")
            lines.append("")
            lines += [f"> {e.strip()}".replace("\n", "\n> ") for e in r.evidence]
            lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nReport: {path.relative_to(ROOT).as_posix()} — {passed} passed, {failed} failed, {skipped} skipped")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--env", type=Path, default=ROOT / ".env")
    parser.add_argument("--project", default=None, help="docker compose project name (for the outage check)")
    parser.add_argument("--no-outage", action="store_true", help="don't stop the Product API")
    parser.add_argument("--report", type=Path, default=ROOT / "docs/test-evidence/integration-report.md")
    args = parser.parse_args()
    env = read_env(args.env)
    env.setdefault("ADMIN_USERNAME", "admin")
    started = time.time()

    flow_product_api()
    flow_database()
    flow_auth(env)
    flow_mcp()
    scenarios_backoffice(env)
    scenarios_ai(args.project, not args.no_outage)
    flow_client_web(args.report.parent / "client-web-answer.png")
    write_report(args.report, started)
    return 0 if all(r.ok is not False for r in RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
