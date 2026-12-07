"""The language model, through any OpenAI-compatible Chat Completions API.

Switching provider or model (Gemini, Groq, Ollama...) only means changing
LLM_BASE_URL / LLM_MODEL / LLM_API_KEY.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import openai
from openai import AsyncOpenAI

from app.config import get_settings


class LlmUnavailable(Exception):
    """The model can't be used right now (not configured, unreachable, rate-limited, failing)."""


@dataclass
class ToolCallRequest:
    id: str
    name: str
    arguments: str  # JSON text, as the model wrote it


@dataclass
class AssistantTurn:
    content: str | None
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    # The message exactly as returned, to append to the history. Some providers attach
    # data to tool calls (e.g. Gemini's thought signatures) that must be sent back as is.
    raw: dict = field(default_factory=dict)


class ChatModel(Protocol):
    async def complete(self, messages: list[dict], tools: list[dict]) -> AssistantTurn: ...


class OpenAICompatibleModel:
    def __init__(self):
        settings = get_settings()
        if not settings.llm_api_key:
            raise LlmUnavailable("LLM_API_KEY is not set")
        self.model = settings.llm_model
        self.reasoning_effort = settings.llm_reasoning_effort or openai.NOT_GIVEN
        self._client = AsyncOpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            timeout=settings.llm_timeout_s,
            max_retries=1,  # bounded: one slow provider call can't hold a request for minutes
        )

    async def complete(self, messages: list[dict], tools: list[dict]) -> AssistantTurn:
        try:
            response = await self._client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=tools or openai.NOT_GIVEN,
                temperature=0,
                reasoning_effort=self.reasoning_effort,
            )
        except openai.APIError as exc:
            status = getattr(exc, "status_code", None)
            raise LlmUnavailable(f"{type(exc).__name__}" + (f" (HTTP {status})" if status else "")) from exc
        if not response.choices:
            raise LlmUnavailable("the model returned no answer")

        message = response.choices[0].message
        calls = [
            ToolCallRequest(id=c.id, name=c.function.name, arguments=c.function.arguments or "{}")
            for c in (message.tool_calls or [])
            if getattr(c, "function", None)
        ]
        raw = message.model_dump(exclude_none=True)
        raw["role"] = "assistant"
        return AssistantTurn(content=message.content, tool_calls=calls, raw=raw)
