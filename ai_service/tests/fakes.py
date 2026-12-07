"""A scripted model and a fake toolbox, so the agent and the API are tested without an LLM or MCP server."""
from __future__ import annotations

import json

from app.llm import AssistantTurn, LlmUnavailable, ToolCallRequest
from app.toolbox import ToolOutcome


def say(text: str) -> AssistantTurn:
    return AssistantTurn(content=text, raw={"role": "assistant", "content": text})


def use(*calls: tuple[str, dict | str]) -> AssistantTurn:
    """A model turn that calls tools: use(("get_product", {"sku": "HB-LAP-1001"}), ...)."""
    requests = [
        ToolCallRequest(id=f"call_{i}", name=name, arguments=args if isinstance(args, str) else json.dumps(args))
        for i, (name, args) in enumerate(calls)
    ]
    raw = {
        "role": "assistant",
        "tool_calls": [
            {"id": r.id, "type": "function", "function": {"name": r.name, "arguments": r.arguments}} for r in requests
        ],
    }
    return AssistantTurn(content=None, tool_calls=requests, raw=raw)


class ScriptedModel:
    def __init__(self, *turns: AssistantTurn | Exception):
        self.turns = list(turns)
        self.requests: list[list[dict]] = []
        self.tools: list[dict] = []

    async def complete(self, messages, tools):
        self.requests.append([dict(m) for m in messages])
        self.tools = tools
        turn = self.turns.pop(0)
        if isinstance(turn, Exception):
            raise turn
        return turn


class FakeToolbox:
    tools = [{"type": "function", "function": {"name": n, "description": n, "parameters": {"type": "object", "properties": {}}}}
             for n in ("list_products", "get_product", "get_product_stock", "get_branch_stock", "find_branches_for_order")]

    def __init__(self, results: dict[str, str | ToolOutcome] | None = None):
        self.results = results or {}
        self.calls: list[tuple[str, dict]] = []

    async def call(self, name, arguments):
        self.calls.append((name, arguments))
        result = self.results.get(name, "{}")
        return result if isinstance(result, ToolOutcome) else ToolOutcome(True, result)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None


LAPTOP_SEARCH = json.dumps({"total": 1, "products": [{"sku": "HB-LAP-1001", "name": "Holberton Student Laptop 14", "unit_price": 799.0}]})
LAPTOP_DETAIL = json.dumps({"sku": "HB-LAP-1001", "name": "Holberton Student Laptop 14", "unit_price": 799.0, "currency": "USD"})
NOT_FOUND = ToolOutcome(False, "ERROR: PRODUCT_NOT_FOUND: No product with SKU 'HB-NOPE-0001' exists in the catalog.")
LLM_DOWN = LlmUnavailable("RateLimitError (HTTP 429)")
