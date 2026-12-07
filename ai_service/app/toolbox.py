"""The agent's tools: whatever the Product MCP server exposes, discovered at connect time.

The AI service has no other way to reach products or stock: no DB connection,
no Product API client. Each question opens one MCP session (Streamable HTTP).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Protocol

from mcp import Client

MAX_RESULT_CHARS = 16_000
_SDK_ERROR_PREFIX = re.compile(r"^Error executing tool \w+: ")


class ToolsUnavailable(Exception):
    """The MCP server can't be reached, so no product or stock data can be obtained."""


@dataclass
class ToolOutcome:
    ok: bool
    content: str  # what the model reads: compact JSON, or "ERROR: <message>"

    @property
    def error_code(self) -> str | None:
        if self.ok:
            return None
        match = re.match(r"ERROR: ([A-Z_]+):", self.content)
        return match.group(1) if match else "ERROR"


class Toolbox(Protocol):
    tools: list[dict]  # OpenAI-style function definitions

    async def call(self, name: str, arguments: dict) -> ToolOutcome: ...


def openai_schema(schema: dict) -> dict:
    """An MCP input schema, made acceptable to every OpenAI-compatible API.

    Inlines `$ref`s (find_branches_for_order's items) and drops `title`s, which some
    providers (Gemini's compatibility layer among them) reject or ignore.
    """
    defs = schema.get("$defs", {})

    def clean(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return clean(defs[node["$ref"].rsplit("/", 1)[-1]])
            return {k: clean(v) for k, v in node.items() if k not in ("title", "$defs")}
        if isinstance(node, list):
            return [clean(v) for v in node]
        return node

    cleaned = clean(schema)
    cleaned.setdefault("type", "object")
    cleaned.setdefault("properties", {})
    return cleaned


def to_content(result) -> ToolOutcome:
    if result.is_error:
        text = " ".join(c.text for c in result.content if getattr(c, "text", None))
        return ToolOutcome(False, "ERROR: " + _SDK_ERROR_PREFIX.sub("", text))
    data = result.structured_content
    if data is None:
        data = " ".join(c.text for c in result.content if getattr(c, "text", None))
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if len(text) > MAX_RESULT_CHARS:
        text = text[:MAX_RESULT_CHARS] + "...[truncated]"
    return ToolOutcome(True, text)


class McpToolbox:
    """`async with McpToolbox(url) as toolbox:` one MCP session for one question."""

    def __init__(self, url: str):
        self._client = Client(url)
        self.tools: list[dict] = []

    async def __aenter__(self) -> McpToolbox:
        try:
            await self._client.__aenter__()
            listed = (await self._client.list_tools()).tools
        except Exception as exc:  # connection refused, DNS, timeout, protocol error...
            raise ToolsUnavailable(f"{type(exc).__name__}: {exc}") from exc
        self.tools = [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description or t.title or t.name,
                    "parameters": openai_schema(t.input_schema),
                },
            }
            for t in listed
        ]
        return self

    async def __aexit__(self, *exc_info) -> None:
        try:
            await self._client.__aexit__(*exc_info)
        except Exception:
            pass  # closing a broken session must not hide the real outcome

    async def call(self, name: str, arguments: dict) -> ToolOutcome:
        try:
            return to_content(await self._client.call_tool(name, arguments))
        except Exception as exc:
            return ToolOutcome(False, f"ERROR: TOOLS_UNAVAILABLE: The tool call failed ({type(exc).__name__}).")
