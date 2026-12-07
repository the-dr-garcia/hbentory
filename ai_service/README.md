# AI Query Service

FastAPI service: `POST /api/ask {"question"}` → `{"answer", "request_id"}`. One agent answers with the Product MCP server's tools (products and stock) through any OpenAI-compatible LLM. See docs/05.

## Layout

```
app/main.py      endpoints, validation, 503 handling, request logs
app/agent.py     tool loop, tool-call records, budgets, grounding check
app/prompts.py   supported question types + system prompt
app/toolbox.py   MCP client (tools discovered at connect time)
app/llm.py       OpenAI-compatible chat model
tests/           pytest with a scripted model and a fake toolbox (no LLM needed)
```

## Run

With Docker, from the repo root: `docker compose up --build ai-service` serves `http://localhost:8001`.

Locally:

```bash
python -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt   # Windows
LLM_API_KEY=... MCP_URL=http://localhost:8002/mcp uvicorn app.main:app --port 8001
pytest -q                                                                          # 29 tests
```

| Env var | Default | |
| --- | --- | --- |
| `MCP_URL` | `http://localhost:8002/mcp` | `http://product-mcp-server:8002/mcp` in compose |
| `LLM_BASE_URL` | Gemini's OpenAI-compatible endpoint | Groq: `https://api.groq.com/openai/v1`, Ollama: `http://host.docker.internal:11434/v1` |
| `LLM_MODEL` | `gemini-3.5-flash-lite` | |
| `LLM_API_KEY` | (none) | In compose: `LLM_API_KEY` from `.env`, else `GEMINI_API_KEY` |
| `LLM_REASONING_EFFORT` | (provider default) | `none`, `low`, `medium` or `high` for reasoning models |
| `AI_DEBUG` | `false` | `true` adds `tool_calls` to responses (they're always logged) |
| `AGENT_MAX_STEPS` / `AGENT_MAX_TOOL_CALLS` | `8` / `12` | Per question |
