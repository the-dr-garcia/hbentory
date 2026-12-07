"""Manual testing of the running MCP server over Streamable HTTP (the transport the AI service uses).

    python -m scripts.try_tools                                       # the manual test checklist
    python -m scripts.try_tools tools                                 # tool definitions (schemas)
    python -m scripts.try_tools call get_product '{"sku": "HB-LAP-1001"}'
    python -m scripts.try_tools --url http://localhost:8002/mcp ...   # default URL

To check Product API failures, stop the API first (docker compose stop external-products-api)
and run `call list_products` or `call get_product '{"sku": "HB-LAP-1001"}'`.
"""
from __future__ import annotations

import argparse
import asyncio
import json

from mcp import Client

CHECKLIST = [
    ("Product listing works", "list_products", {"limit": 3}),
    ("Listing with a search", "list_products", {"query": "keyboard"}),
    ("Listing by category", "list_products", {"category": "Laptops"}),
    ("Paging", "list_products", {"limit": 2, "offset": 38, "include_discontinued": True}),
    ("Categories", "list_categories", {}),
    ("Product detail lookup works", "get_product", {"sku": "HB-LAP-1001"}),
    ("SKU is case-insensitive", "get_product", {"sku": " hb-kbd-4101 "}),
    ("Unknown SKU", "get_product", {"sku": "HB-NOPE-0001"}),
    ("Numeric id instead of SKU", "get_product", {"sku": "1"}),
    ("Malformed SKU", "get_product", {"sku": "../health"}),
    ("Unknown category", "list_products", {"category": "Spaceships"}),
    ("Page size out of range", "list_products", {"limit": 100}),
    ("Branches", "list_branches", {}),
    ("Stock of one product across branches", "get_product_stock", {"sku": "HB-KBD-4101"}),
    ("Stock of one branch (by city)", "get_branch_stock", {"branch": "Guadalajara"}),
    ("Unknown branch", "get_branch_stock", {"branch": "Cancun"}),
    ("Order one branch can fill", "find_branches_for_order",
     {"items": [{"sku": "HB-LAP-1001", "quantity": 3}, {"sku": "HB-MSE-4201", "quantity": 5}]}),
    ("Order that needs two branches", "find_branches_for_order",
     {"items": [{"sku": "HB-LAP-1001", "quantity": 15}, {"sku": "HB-CAM-5101", "quantity": 1}]}),
    ("Order no combination can fill", "find_branches_for_order",
     {"items": [{"sku": "HB-LAP-1001", "quantity": 99}, {"sku": "HB-NOPE-0001", "quantity": 1}]}),
]


def show(result) -> str:
    if result.is_error:
        return "ERROR  " + result.content[0].text
    data = result.structured_content
    if "products" in data:
        rows = "\n".join(
            f"         {p['sku']:<12} {p['name']:<34} {p['unit_price']:>8.2f} {p['currency']}"
            + ("  (discontinued)" if p["discontinued"] else "")
            for p in data["products"]
        )
        head = (f"OK     total={data['total']} offset={data['offset']} limit={data['limit']} "
                f"has_more={data['has_more']} next_offset={data['next_offset']}")
        return f"{head}\n{rows}" if rows else head
    return "OK     " + json.dumps(data, ensure_ascii=False)


async def checklist(url: str) -> None:
    async with Client(url) as client:
        tools = (await client.list_tools()).tools
        print(f"Connected to {url}: tools = {[t.name for t in tools]}\n")
        for title, tool, args in CHECKLIST:
            print(f"## {title}\n   {tool}({json.dumps(args)})")
            print("   " + show(await client.call_tool(tool, args)) + "\n")


async def list_tool_definitions(url: str) -> None:
    async with Client(url) as client:
        for tool in (await client.list_tools()).tools:
            print(json.dumps(tool.model_dump(by_alias=True, exclude_none=True), indent=2))


async def call_one(url: str, tool: str, args: str) -> None:
    async with Client(url) as client:
        print(show(await client.call_tool(tool, json.loads(args))))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://localhost:8002/mcp")
    parser.add_argument("command", nargs="?", default="checklist", choices=["checklist", "tools", "call"])
    parser.add_argument("tool", nargs="?")
    parser.add_argument("args", nargs="?", default="{}")
    ns = parser.parse_args()
    if ns.command == "tools":
        asyncio.run(list_tool_definitions(ns.url))
    elif ns.command == "call":
        if not ns.tool:
            parser.error("call needs a tool name")
        asyncio.run(call_one(ns.url, ns.tool, ns.args))
    else:
        asyncio.run(checklist(ns.url))


if __name__ == "__main__":
    main()
