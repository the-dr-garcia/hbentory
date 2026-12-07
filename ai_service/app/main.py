"""AI Query Service: POST /api/ask {"question"} -> {"answer"}.

Each request is independent (no conversation history): one MCP session, one agent run.

Run:  uvicorn app.main:app --port 8001
"""
from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from app.agent import run_agent
from app.config import get_settings
from app.llm import ChatModel, LlmUnavailable, OpenAICompatibleModel
from app.prompts import QUESTION_TYPES
from app.toolbox import McpToolbox, ToolsUnavailable

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("ai_service")

TOOLS_DOWN = (
    "Product and stock information is unavailable right now, so I can't answer that. "
    "Please try again in a few minutes."
)
ASSISTANT_DOWN = "The assistant is unavailable right now. Please try again in a few minutes."


class AskRequest(BaseModel):
    question: str = Field(description="One question about HBntory products or stock.")

    @field_validator("question")
    @classmethod
    def _check(cls, value: str) -> str:
        value = value.strip()
        limit = get_settings().max_question_chars
        if not value:
            raise ValueError("Please type a question.")
        if len(value) > limit:
            raise ValueError(f"Please keep the question under {limit} characters.")
        return value


class ToolCallOut(BaseModel):
    step: int
    tool: str
    arguments: dict
    ok: bool
    error: str | None
    ms: int


class AskResponse(BaseModel):
    answer: str
    request_id: str
    tool_calls: list[ToolCallOut] | None = Field(
        default=None, description="Only when AI_DEBUG=true: the tool calls the agent made."
    )


def get_model_factory() -> Callable[[], ChatModel]:
    return OpenAICompatibleModel  # raises LlmUnavailable when not configured


def get_toolbox_factory() -> Callable[[], McpToolbox]:
    return lambda: McpToolbox(get_settings().mcp_url)


app = FastAPI(title="HBntory AI Query Service", version="1.0")


@app.exception_handler(RequestValidationError)
async def invalid_question(request: Request, exc: RequestValidationError):
    messages = [str(e.get("ctx", {}).get("error") or e.get("msg")) for e in exc.errors()]
    message = next((m for m in messages if m.startswith("Please")), "Send JSON like {\"question\": \"...\"}.")
    return JSONResponse(status_code=422, content={"answer": message, "detail": messages})


@app.post("/api/ask", response_model=AskResponse, response_model_exclude_none=True)
async def ask(
    body: AskRequest,
    model_factory: Callable[[], ChatModel] = Depends(get_model_factory),
    toolbox_factory: Callable[[], McpToolbox] = Depends(get_toolbox_factory),
):
    settings = get_settings()
    request_id = uuid.uuid4().hex[:12]
    started = time.perf_counter()
    logger.info("[%s] question (%d chars): %r", request_id, len(body.question), body.question[:200])

    def reply(answer: str, status: int = 200, tool_calls=None) -> JSONResponse:
        payload = AskResponse(
            answer=answer,
            request_id=request_id,
            tool_calls=[ToolCallOut(**vars(r)) for r in tool_calls] if settings.ai_debug and tool_calls is not None else None,
        )
        content = payload.model_dump()
        if content["tool_calls"] is None:  # only the debug field is optional; nested nulls stay
            del content["tool_calls"]
        return JSONResponse(
            status_code=status,
            content=content,
            headers={"X-Request-ID": request_id},
        )

    try:
        model = model_factory()
        async with toolbox_factory() as toolbox:
            result = await run_agent(
                body.question,
                model,
                toolbox,
                max_steps=settings.agent_max_steps,
                max_tool_calls=settings.agent_max_tool_calls,
                request_id=request_id,
            )
    except ToolsUnavailable as exc:
        logger.error("[%s] MCP server unavailable: %s", request_id, exc)
        return reply(TOOLS_DOWN, 503)
    except LlmUnavailable as exc:
        logger.error("[%s] LLM unavailable: %s", request_id, exc)
        return reply(ASSISTANT_DOWN, 503)

    logger.info(
        "[%s] outcome=%s tool_calls=%d model_turns=%d ms=%d",
        request_id, result.outcome, len(result.tool_calls), result.model_turns,
        round((time.perf_counter() - started) * 1000),
    )
    return reply(result.answer, tool_calls=result.tool_calls)


@app.get("/api/question-types")
def question_types() -> list[dict]:
    """The supported question types with examples (for the client's hints)."""
    return [{k: t[k] for k in ("id", "title", "description", "examples")} for t in QUESTION_TYPES]


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
