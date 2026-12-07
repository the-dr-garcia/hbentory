"""POST /api/ask and friends, with the model and the toolbox replaced by fakes."""
import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.llm import LlmUnavailable
from app.main import ASSISTANT_DOWN, TOOLS_DOWN, app, get_model_factory, get_toolbox_factory
from app.toolbox import ToolsUnavailable
from tests.fakes import LAPTOP_DETAIL, LLM_DOWN, FakeToolbox, ScriptedModel, say, use


@pytest.fixture
def setup():
    state = {"model": ScriptedModel(say("Hello")), "toolbox": FakeToolbox()}
    app.dependency_overrides[get_model_factory] = lambda: (lambda: state["model"])
    app.dependency_overrides[get_toolbox_factory] = lambda: (lambda: state["toolbox"])
    yield state
    app.dependency_overrides.clear()


@pytest.fixture
def client(setup):
    with TestClient(app) as c:
        yield c


def test_ask_returns_a_grounded_answer(setup, client):
    setup["model"] = ScriptedModel(use(("get_product", {"sku": "HB-LAP-1001"})), say("HB-LAP-1001 costs 799.00 USD."))
    setup["toolbox"] = FakeToolbox({"get_product": LAPTOP_DETAIL})
    response = client.post("/api/ask", json={"question": "  Price of HB-LAP-1001?  "})
    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "HB-LAP-1001 costs 799.00 USD."
    assert body["request_id"] == response.headers["x-request-id"]
    assert "tool_calls" not in body  # internal details stay out unless AI_DEBUG is on
    assert setup["toolbox"].calls == [("get_product", {"sku": "HB-LAP-1001"})]


def test_debug_mode_shows_tool_calls(setup, client, monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_debug", True)
    setup["model"] = ScriptedModel(use(("get_product", {"sku": "HB-LAP-1001"})), say("799 USD for HB-LAP-1001."))
    setup["toolbox"] = FakeToolbox({"get_product": LAPTOP_DETAIL})
    calls = client.post("/api/ask", json={"question": "Price of HB-LAP-1001?"}).json()["tool_calls"]
    assert calls == [{"step": 1, "tool": "get_product", "arguments": {"sku": "HB-LAP-1001"}, "ok": True, "error": None, "ms": calls[0]["ms"]}]


def test_tool_calls_are_logged(setup, client, caplog):
    setup["model"] = ScriptedModel(use(("get_branch_stock", {"branch": "GDL-01"})), say("GDL-01 has 5 products."))
    with caplog.at_level("INFO", logger="ai_service"):
        client.post("/api/ask", json={"question": "What does GDL-01 have?"})
    logged = caplog.text
    assert '"tool": "get_branch_stock"' in logged and '"arguments": {"branch": "GDL-01"}' in logged
    assert "outcome=answered tool_calls=1" in logged


@pytest.mark.parametrize("payload,message", [
    ({"question": "   "}, "Please type a question."),
    ({"question": "x" * 501}, "Please keep the question under 500 characters."),
    ({}, "Send JSON like"),
    ({"question": 42}, "Send JSON like"),
])
def test_invalid_questions(client, payload, message):
    response = client.post("/api/ask", json=payload)
    assert response.status_code == 422 and response.json()["answer"].startswith(message)


def test_llm_not_configured(setup, client):
    def broken():
        raise LlmUnavailable("LLM_API_KEY is not set")
    app.dependency_overrides[get_model_factory] = lambda: broken
    response = client.post("/api/ask", json={"question": "Laptops?"})
    assert response.status_code == 503 and response.json()["answer"] == ASSISTANT_DOWN


def test_llm_failing_mid_answer(setup, client):
    setup["model"] = ScriptedModel(use(("list_products", {"query": "laptop"})), LLM_DOWN)
    response = client.post("/api/ask", json={"question": "Laptops?"})
    assert response.status_code == 503 and response.json()["answer"] == ASSISTANT_DOWN


def test_mcp_server_unreachable(setup, client):
    class Down(FakeToolbox):
        async def __aenter__(self):
            raise ToolsUnavailable("ConnectError")
    setup["toolbox"] = Down()
    response = client.post("/api/ask", json={"question": "Laptops?"})
    assert response.status_code == 503 and response.json()["answer"] == TOOLS_DOWN


def test_question_types_hide_tool_names(client):
    types = client.get("/api/question-types").json()
    assert {t["id"] for t in types} >= {"product_details", "product_availability", "branch_inventory", "order_planning"}
    assert all(set(t) == {"id", "title", "description", "examples"} for t in types)


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}
