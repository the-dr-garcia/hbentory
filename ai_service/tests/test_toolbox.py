"""MCP -> model adapters: schemas, results, unreachable server."""
import asyncio
from types import SimpleNamespace

import pytest

from app.toolbox import McpToolbox, ToolsUnavailable, openai_schema, to_content

ORDER_SCHEMA = {  # the shape MCP gives find_branches_for_order
    "$defs": {"OrderItem": {"title": "OrderItem", "type": "object", "required": ["sku", "quantity"], "properties": {
        "sku": {"title": "Sku", "type": "string", "maxLength": 64},
        "quantity": {"title": "Quantity", "type": "integer", "minimum": 1}}}},
    "title": "find_branches_for_orderArguments",
    "type": "object",
    "required": ["items"],
    "properties": {"items": {"title": "Items", "type": "array", "maxItems": 20, "items": {"$ref": "#/$defs/OrderItem"}}},
}


def test_schema_refs_are_inlined_and_titles_dropped():
    schema = openai_schema(ORDER_SCHEMA)
    assert "$defs" not in schema and "title" not in str(schema)
    item = schema["properties"]["items"]["items"]
    assert item["required"] == ["sku", "quantity"] and item["properties"]["quantity"]["minimum"] == 1


def test_schema_without_properties_gets_an_empty_object():
    assert openai_schema({}) == {"type": "object", "properties": {}}


def text(t):
    return SimpleNamespace(text=t)


def test_results_become_compact_json_and_errors_lose_the_sdk_prefix():
    ok = to_content(SimpleNamespace(is_error=False, structured_content={"sku": "HB-LAP-1001", "name": "Laptop é"}, content=[]))
    assert ok.ok and ok.content == '{"sku":"HB-LAP-1001","name":"Laptop é"}'
    err = to_content(SimpleNamespace(is_error=True, structured_content=None, content=[
        text("Error executing tool get_product: PRODUCT_NOT_FOUND: No product with SKU 'X'.")]))
    assert not err.ok and err.content == "ERROR: PRODUCT_NOT_FOUND: No product with SKU 'X'."
    assert err.error_code == "PRODUCT_NOT_FOUND"


def test_large_results_are_truncated():
    big = to_content(SimpleNamespace(is_error=False, structured_content={"x": "y" * 20000}, content=[]))
    assert len(big.content) < 16100 and big.content.endswith("...[truncated]")


def test_unreachable_mcp_server():
    async def connect():
        async with McpToolbox("http://127.0.0.1:9/mcp"):
            pass
    with pytest.raises(ToolsUnavailable):
        asyncio.run(connect())
