"""The Claude path: used when ANTHROPIC_API_KEY is set. A fake Anthropic
client stands in for the API, so these tests need no key or network."""

import dataclasses

import anthropic
from fastapi.testclient import TestClient

from chatbot.agent import ChatAgent
from chatbot.config import Settings, load_settings
from chatbot.notify import Notifier
from chatbot.providers import FALLBACK_BETA, TOOL_SCHEMAS, ClaudeBackend, GeminiBackend, run_tool
from chatbot.server import create_app
from chatbot.store import Store
from chatbot.tests.fake_claude import FakeClaude, reply, status_error, text, timeout_error, tool, tool_results
from chatbot.tests.test_agent_and_server import settings as gemini_settings
from chatbot.tests.test_knowledge import make_kb


def settings(key="test-key", model="fake-model", fallback_models=("backup-model",), gemini_key=None) -> Settings:
    return dataclasses.replace(gemini_settings(key=gemini_key), anthropic_api_key=key,
                               model=model, fallback_models=fallback_models)


# ----- choosing the provider ----------------------------------------------------
def test_claude_key_wins_over_gemini_key():
    both = settings(gemini_key="g-key")
    assert both.provider == "claude"
    kb, _ = make_kb()
    assert isinstance(ChatAgent(kb, both).backend, ClaudeBackend)


def test_gemini_is_used_without_a_claude_key():
    for empty in (None, "", "   ", "your_claude_api_key_here"):
        cfg = dataclasses.replace(gemini_settings(), anthropic_api_key=empty)
        assert cfg.provider == "gemini"
        kb, _ = make_kb()
        assert isinstance(ChatAgent(kb, cfg).backend, GeminiBackend)


def test_load_settings_picks_models_for_the_provider(monkeypatch):
    for var in ("ANTHROPIC_API_KEY", "CLAUDE_MODEL", "CLAUDE_FALLBACK_MODELS", "GEMINI_MODEL", "GEMINI_FALLBACK_MODELS"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "g-key")
    gem = load_settings()
    assert gem.provider == "gemini" and gem.model == "gemini-3.8-flash" and gem.fallback_models

    monkeypatch.setenv("ANTHROPIC_API_KEY", "a-key")
    claude = load_settings()
    assert claude.provider == "claude" and claude.model == "claude-opus-5-5" and claude.fallback_models == ()
    monkeypatch.setenv("CLAUDE_MODEL", "claude-sonnet-5-5")
    assert load_settings().model == "claude-sonnet-5-5"


def test_status_reports_the_provider():
    kb, _ = make_kb()
    client = TestClient(create_app(settings(), kb=kb, index_on_startup=False))
    status = client.get("/api/status").json()
    assert status["provider"] == "claude" and status["api_key_configured"] is True
    client = TestClient(create_app(gemini_settings(), kb=kb, index_on_startup=False))
    assert client.get("/api/status").json()["provider"] == "gemini"


# ----- the Claude agent ---------------------------------------------------------
def site_script(n, params):
    """First call: ask for three tools. Second call: answer from their results."""
    results = tool_results(params)
    if not results:
        system = params["system"][0]["text"]
        assert "Acme" in system and "Services" in system
        return reply(tool("search_website", query="lead scoring"),
                     tool("read_webpage", url="http://site.test/site/contact.html"),
                     tool("read_webpage", url="http://127.0.0.1:8000/api/v1/leads"))
    found, page, blocked = (r["content"] for r in results)
    assert "error" in blocked  # private addresses are never fetched
    return reply(text(f"Top section: {found['results'][0]['section']}. Contact: {page['title']} ✨\n"
                      "FOLLOWUPS: What does the CRM do? | How do I get in touch?"))


def make_agent():
    kb, _ = make_kb()
    kb.build()
    claude = FakeClaude(site_script)
    return ChatAgent(kb, settings(), client=claude), claude, kb


def test_agent_uses_tools_returns_sources_and_keeps_history():
    agent, claude, _ = make_agent()
    result = agent.chat("s1", "How do you score leads?")
    assert "Lead scoring" in result.reply and "FOLLOWUPS" not in result.reply
    assert result.followups == ["What does the CRM do?", "How do I get in touch?"]
    titles = {s["title"] for s in result.sources}
    assert {"Services", "Contact"} <= titles
    assert [c["tool"] for c in result.tool_calls] == ["search_website", "read_webpage", "read_webpage"]
    # The tool round trip: assistant turn sent back as-is, all results in ONE user message.
    second = claude.calls[1]["messages"]
    assert second[-2]["role"] == "assistant" and len(tool_results(claude.calls[1])) == 3

    agent.chat("s1", "And how do I contact you?")
    first_call_of_turn = claude.calls[2]["messages"]
    assert len(first_call_of_turn) == 3  # previous visitor + assistant text, then the new message
    assert all(isinstance(m["content"], str) for m in first_call_of_turn)  # no old thinking/tool blocks
    agent.reset("s1")
    agent.chat("s1", "hi")
    assert len(claude.calls[4]["messages"]) == 1


def test_request_shape():
    agent, claude, _ = make_agent()
    agent.chat("s", "hi")
    params = claude.calls[0]
    assert params["model"] == "fake-model" and params["max_tokens"] == 16000
    assert params["output_config"] == {"effort": "medium"}
    assert params["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "thinking" not in params and "temperature" not in params  # adaptive thinking is the default
    assert "fallbacks" not in params  # only for models that support server-side fallback
    assert {t["name"] for t in params["tools"]} == {
        "search_website", "read_webpage", "list_website_pages", "save_lead", "get_call_slots", "book_call"}


def test_supported_models_get_refusal_fallback():
    kb, _ = make_kb()
    claude = FakeClaude(lambda n, p: reply(text("hello")))
    ChatAgent(kb, settings(model="claude-opus-5-5"), client=claude).chat("s", "hi")
    assert claude.calls[0]["betas"] == [FALLBACK_BETA] and claude.calls[0]["fallbacks"] == "default"


def test_refusal_gives_polite_reply():
    kb, _ = make_kb()
    claude = FakeClaude(lambda n, p: reply(stop="refusal"))
    result = ChatAgent(kb, settings(), client=claude).chat("s", "something off-limits")
    assert "can't help with that" in result.reply and "Acme" in result.reply


def test_tool_schemas_match_tool_functions():
    agent, _, _ = make_agent()
    import inspect
    from chatbot.agent import _Context, _Tracker, build_action_tools, build_tools
    tracker = _Tracker()
    ctx = _Context(agent.store, agent.notifier, agent.settings, "s", "")
    functions = {f.__name__: f for f in [*build_tools(agent.kb, tracker), *build_action_tools(ctx, tracker)]}
    for schema in TOOL_SCHEMAS:
        params = inspect.signature(functions[schema["name"]]).parameters
        assert set(schema["input_schema"]["properties"]) == set(params), schema["name"]
        required = {n for n, p in params.items() if p.default is inspect.Parameter.empty}
        assert set(schema["input_schema"]["required"]) == required, schema["name"]


def test_bad_tool_calls_come_back_as_errors():
    functions = {"search_website": lambda query: {"ok": query}}
    assert run_tool(functions, "nope", {}) == ({"error": "Unknown tool 'nope'."}, True)
    out, is_error = run_tool(functions, "search_website", {})
    assert is_error and "Bad arguments" in out["error"]
    assert run_tool(functions, "search_website", {"query": "x", "extra": 1}) == ({"ok": "x"}, False)


def test_missing_api_key_gives_clear_503():
    kb, _ = make_kb()
    agent = ChatAgent(kb, settings(key=None))
    client = TestClient(create_app(settings(key=None), kb=kb, agent=agent, index_on_startup=False))
    res = client.post("/api/chat", json={"session_id": "x", "message": "hello"})
    assert res.status_code == 503 and "ANTHROPIC_API_KEY" in res.json()["detail"]


def test_rejected_api_key_gives_clear_503():
    kb, _ = make_kb()
    claude = FakeClaude(lambda n, p: status_error(anthropic.AuthenticationError, 401, "invalid x-api-key"))
    agent = ChatAgent(kb, settings(), client=claude)
    client = TestClient(create_app(settings(), kb=kb, agent=agent, index_on_startup=False))
    res = client.post("/api/chat", json={"session_id": "x", "message": "hello"})
    assert res.status_code == 503 and "rejected" in res.json()["detail"]
    assert len(claude.calls) == 1  # a bad key is not retried on other models


class BusyThenOk:
    def __init__(self, failures):
        self.failures, self.models_used = failures, []

    def __call__(self, n, params):
        self.models_used.append(params["model"])
        if len(self.models_used) <= self.failures:
            return status_error(anthropic.OverloadedError, 529, "overloaded")
        return reply(text("ok"), model=params["model"])


def test_busy_model_falls_back_to_next_model():
    kb, _ = make_kb()
    busy = BusyThenOk(failures=1)  # the SDK has already retried before this surfaces
    result = ChatAgent(kb, settings(), client=FakeClaude(busy)).chat("s", "hi")
    assert result.reply == "ok" and result.model == "backup-model"
    assert busy.models_used == ["fake-model", "backup-model"]


def test_all_models_busy_gives_friendly_error():
    kb, _ = make_kb()
    agent = ChatAgent(kb, settings(), client=FakeClaude(BusyThenOk(failures=99)))
    client = TestClient(create_app(settings(), kb=kb, agent=agent, index_on_startup=False))
    res = client.post("/api/chat", json={"session_id": "x", "message": "hello"})
    assert res.status_code == 502 and "busy" in res.json()["detail"]


def test_timeout_moves_to_next_model():
    used = []

    def slow_then_ok(n, params):
        used.append(params["model"])
        return timeout_error() if params["model"] == "fake-model" else reply(text("ok"), model=params["model"])

    kb, _ = make_kb()
    result = ChatAgent(kb, settings(), client=FakeClaude(slow_then_ok)).chat("s", "hi")
    assert result.model == "backup-model" and used == ["fake-model", "backup-model"]


def test_failed_model_is_skipped_on_next_message():
    kb, _ = make_kb()
    busy = BusyThenOk(failures=1)
    agent = ChatAgent(kb, settings(), client=FakeClaude(busy))
    agent.chat("s", "first")
    agent.chat("s", "second")
    assert busy.models_used == ["fake-model", "backup-model", "backup-model"]


def test_too_many_tool_rounds_stops():
    kb, _ = make_kb()
    kb.build()
    claude = FakeClaude(lambda n, p: reply(tool("list_website_pages")))
    agent = ChatAgent(kb, settings(), client=claude)
    client = TestClient(create_app(settings(), kb=kb, agent=agent, index_on_startup=False))
    res = client.post("/api/chat", json={"session_id": "x", "message": "loop"})
    assert res.status_code == 502 and len(claude.calls) == 10



def test_real_sdk_request_and_tool_round_trip():
    """Runs the real Anthropic SDK against a mocked HTTP endpoint: checks the JSON
    actually sent, and that the assistant turn (thinking included) goes back as-is."""
    import json as _json

    import httpx2

    bodies = []

    def handler(request):
        body = _json.loads(request.content)
        bodies.append({"headers": dict(request.headers), "body": body})
        usage = {"input_tokens": 10, "output_tokens": 5}
        if len(bodies) == 1:
            content = [{"type": "thinking", "thinking": "", "signature": "sig-1"},
                       {"type": "tool_use", "id": "toolu_a", "name": "search_website", "input": {"query": "lead scoring"}}]
            stop = "tool_use"
        else:
            content = [{"type": "text", "text": "Leads are scored out of 100 ✨ (see the Services page)"}]
            stop = "end_turn"
        return httpx2.Response(200, json={"id": f"msg_{len(bodies)}", "type": "message", "role": "assistant",
                                          "model": body["model"], "content": content, "stop_reason": stop,
                                          "stop_sequence": None, "usage": usage})

    kb, _ = make_kb()
    kb.build()
    client = anthropic.Anthropic(api_key="test-key", max_retries=0,
                                 http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))
    agent = ChatAgent(kb, settings(model="claude-opus-5-5"), client=client)
    result = agent.chat("s", "How do you score leads?")

    assert "scored out of 100" in result.reply and result.model == "claude-opus-5-5"
    first, second = bodies[0], bodies[1]
    assert "server-side-fallback-2026-07-01" in first["headers"]["anthropic-beta"]
    assert first["body"]["fallbacks"] == "default" and first["body"]["output_config"] == {"effort": "medium"}
    sent_back = second["body"]["messages"]
    assert sent_back[-2] == {"role": "assistant", "content": [
        {"type": "thinking", "thinking": "", "signature": "sig-1"},
        {"type": "tool_use", "id": "toolu_a", "name": "search_website", "input": {"query": "lead scoring"}}]}
    tool_result = sent_back[-1]["content"][0]
    assert tool_result["type"] == "tool_result" and tool_result["tool_use_id"] == "toolu_a"
    assert "Lead scoring" in tool_result["content"]


def draft_then_fix(n, params):
    """1: search. 2: a draft with an invented price. 3 (revision): fixed text."""
    if n == 0:
        return reply(tool("search_website", query="lead scoring"))
    if n == 1:
        return reply(text("Scored out of 100 ✨ and it costs $499 per month.\nFOLLOWUPS: What is Hot?"))
    return reply(text("Leads are scored out of 100 ✨. The website doesn't list prices; the team can confirm."))


def test_agent_revises_unsupported_facts():
    kb, _ = make_kb()
    kb.build()
    claude = FakeClaude(draft_then_fix)
    result = ChatAgent(kb, settings(), client=claude, store=Store(":memory:")).chat("s", "pricing?")
    assert "$499" not in result.reply and "doesn't list prices" in result.reply
    assert result.verification == {"confidence": "medium", "facts_checked": 0, "unsupported": [], "revised": True}
    assert result.followups == ["What is Hot?"]
    revision = claude.calls[2]
    assert "tools" not in revision  # the revision pass can't call tools
    assert revision["output_config"] == {"effort": "low"} and "$499" in revision["messages"][0]["content"]


def test_action_confirmed_even_if_model_then_fails():
    def book_then_quota(n, params):
        if n == 0:
            return reply(tool("get_call_slots"))
        if n == 1:
            slot = tool_results(params)[0]["content"]["slots"][0]["slot_id"]
            return reply(tool("book_call", slot_id=slot, name="Asha", consent=True,
                              phone="+91 90000 11111", summary="pricing"))
        return status_error(anthropic.RateLimitError, 429, "rate limited")  # every model, after booking

    kb, _ = make_kb()
    store = Store(":memory:")
    agent = ChatAgent(kb, settings(), client=FakeClaude(book_then_quota), store=store,
                      notifier=Notifier(settings(), background=False))
    result = agent.chat("s", "I'm Asha, a human please, +91 90000 11111")
    assert "reference C-1" in result.reply and result.events[0]["type"] == "call_booked"
    assert len(store.list_bookings()) == 1


def test_lead_confirmation_has_no_website_badge_and_says_team_not_notified():
    seen = {}

    def save_lead(n, params):
        if n == 0:
            return reply(tool("save_lead", consent=True, name="Neha", email="neha@example.com", budget="1 lakh"))
        seen["result"] = tool_results(params)[0]["content"]
        return reply(text("Thanks Neha! ✨ Your details are saved (L-1)."))

    kb, _ = make_kb()
    agent = ChatAgent(kb, settings(), client=FakeClaude(save_lead), store=Store(":memory:"))
    result = agent.chat("s", "yes, I'm Neha, neha@example.com, budget 1 lakh")
    assert seen["result"]["team_notified"] is False and seen["result"]["reference"] == "L-1"
    assert result.verification["confidence"] == "none"  # the chat page shows no website badge


def test_lead_with_made_up_email_is_refused_back_to_the_model():
    seen = {}

    def invent(n, params):
        if n == 0:
            return reply(tool("save_lead", consent=True, email="someone@else.com"))
        seen["result"] = tool_results(params)[0]
        return reply(text("Could you share your email?"))

    kb, _ = make_kb()
    store = Store(":memory:")
    ChatAgent(kb, settings(), client=FakeClaude(invent), store=store).chat("s", "yes contact me")
    assert seen["result"]["content"]["saved"] is False and store.list_leads() == []
