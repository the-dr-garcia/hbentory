"""One agent, one question: let the model call MCP tools until it can answer.

    question -> [model -> tool calls -> results]* -> answer -> grounding check

Every tool call is recorded (name, arguments, outcome, duration) and logged,
so what the agent did for any request can be inspected.
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import asdict, dataclass, field

from app.llm import ChatModel
from app.prompts import OUT_OF_SCOPE, system_prompt
from app.toolbox import Toolbox, ToolOutcome

logger = logging.getLogger("ai_service.agent")

# SKU-shaped tokens (HB-LAP-1001). Branch codes (MTY-01) have two parts and don't match.
SKU_TOKEN = re.compile(r"\b[A-Z0-9]{2,}-[A-Z0-9]{2,}-[A-Z0-9]{2,}\b")

STEP_LIMIT_ANSWER = (
    "I couldn't finish looking that up. Please ask a more specific question, "
    "for example about one product or one branch."
)
UNGROUNDED_ANSWER = (
    "I couldn't verify every detail of that answer against our product and stock data, "
    "so I won't guess. Please ask about a specific product or branch."
)
GROUNDING_RETRY = (
    "Your answer mentions {skus}, which do not appear in any tool result. Answer again using "
    "only data returned by the tools; call a tool if you need more information."
)


@dataclass
class ToolCallRecord:
    step: int
    tool: str
    arguments: dict
    ok: bool
    error: str | None
    ms: int


@dataclass
class AgentResult:
    answer: str
    outcome: str  # answered | out_of_scope | step_limit | ungrounded
    tool_calls: list[ToolCallRecord] = field(default_factory=list)
    model_turns: int = 0


def _skus(text: str) -> set[str]:
    return set(SKU_TOKEN.findall(text.upper()))


async def run_agent(
    question: str,
    model: ChatModel,
    toolbox: Toolbox,
    *,
    max_steps: int = 8,
    max_tool_calls: int = 12,
    request_id: str = "-",
) -> AgentResult:
    messages: list[dict] = [
        {"role": "system", "content": system_prompt()},
        {"role": "user", "content": question},
    ]
    records: list[ToolCallRecord] = []
    seen = _skus(question)  # SKUs the answer may mention: the user's own, plus any a tool returned
    retried_grounding = False

    for step in range(1, max_steps + 1):
        turn = await model.complete(messages, toolbox.tools)
        messages.append(turn.raw or {"role": "assistant", "content": turn.content})

        if not turn.tool_calls:
            answer = (turn.content or "").strip()
            unknown = _skus(answer) - seen
            if unknown and not retried_grounding:
                retried_grounding = True
                logger.warning("[%s] ungrounded SKUs in answer: %s; asking again", request_id, sorted(unknown))
                messages.append({"role": "user", "content": GROUNDING_RETRY.format(skus=", ".join(sorted(unknown)))})
                continue
            if unknown:
                logger.warning("[%s] answer still ungrounded: %s", request_id, sorted(unknown))
                return AgentResult(UNGROUNDED_ANSWER, "ungrounded", records, step)
            if not answer:
                return AgentResult(STEP_LIMIT_ANSWER, "step_limit", records, step)
            outcome = "out_of_scope" if answer == OUT_OF_SCOPE else "answered"
            return AgentResult(answer, outcome, records, step)

        for call in turn.tool_calls:
            if len(records) >= max_tool_calls:
                content = "ERROR: TOO_MANY_CALLS: Tool budget used up. Answer with what you have."
                messages.append({"role": "tool", "tool_call_id": call.id, "content": content})
                continue
            started = time.perf_counter()
            try:
                arguments = json.loads(call.arguments or "{}")
                if not isinstance(arguments, dict):
                    raise ValueError("not a JSON object")
            except ValueError as exc:
                arguments = {}
                result = ToolOutcome(False, f"ERROR: INVALID_ARGUMENT: The tool arguments were not valid JSON ({exc}).")
            else:
                result = await toolbox.call(call.name, arguments)
            # SKUs in results and in errors ("HB-X-1 was not found") are both grounded facts.
            seen |= _skus(result.content)

            record = ToolCallRecord(
                step, call.name, arguments, result.ok, result.error_code,
                round((time.perf_counter() - started) * 1000),
            )
            records.append(record)
            logger.info("[%s] tool %s", request_id, json.dumps(asdict(record), ensure_ascii=False))
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result.content})

    return AgentResult(STEP_LIMIT_ANSWER, "step_limit", records, max_steps)
