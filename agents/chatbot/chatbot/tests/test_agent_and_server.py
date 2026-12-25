from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient

from chatbot.agent import ChatAgent
from chatbot.config import Settings
from chatbot.server import create_app
from chatbot.tests.test_knowledge import make_kb


def settings(key="test-key"):
    from pathlib import Path
    return Settings(gemini_api_key=key, model="fake-model", fallback_models=("backup-model",), site_name="Acme", avatar_name="Pip", suggestions=("Q1?",), sites=("http://site.test/site/index.html",),
                    max_pages=10, host="127.0.0.1", port=8100, specimen_dir=Path("/nonexistent"),
                    db_path=":memory:", admin_api_key="admin-secret")


class FakeModels:
    """Imitates automatic function calling: calls the tools, then answers."""

    def __init__(self):
        self.calls = []

    def generate_content(self, model, contents, config):
        self.calls.append(contents)
        tools = {fn.__name__: fn for fn in config.tools}
        found = tools["search_website"]("lead scoring")
        page = tools["read_webpage"]("http://site.test/site/contact.html")
        blocked = tools["read_webpage"]("http://127.0.0.1:8000/api/v1/leads")
        assert "error" in blocked
        assert "Acme" in config.system_instruction and "Services" in config.system_instruction
        return SimpleNamespace(
            text=f"Top section: {found['results'][0]['section']}. Contact: {page['title']} ✨\n"
            "FOLLOWUPS: What does the CRM do? | How do I get in touch?"
        )


def make_agent():
    kb, _ = make_kb()
    kb.build()
    models = FakeModels()
    return ChatAgent(kb, settings(), client=SimpleNamespace(models=models)), models, kb


def test_agent_uses_tools_returns_sources_and_keeps_history():
    agent, models, _ = make_agent()
    result = agent.chat("s1", "How do you score leads?")
    assert "Lead scoring" in result.reply and "FOLLOWUPS" not in result.reply
    assert result.followups == ["What does the CRM do?", "How do I get in touch?"]
    titles = {s["title"] for s in result.sources}
    assert {"Services", "Contact"} <= titles
    assert [c["tool"] for c in result.tool_calls] == ["search_website", "read_webpage", "read_webpage"]

    agent.chat("s1", "And how do I contact you?")
    second_call = models.calls[1]
    assert len(second_call) == 3  # previous user + model turn, then the new message
    agent.reset("s1")
    agent.chat("s1", "hi")
    assert len(models.calls[2]) == 1


def test_server_endpoints():
    agent, _, kb = make_agent()
    client = TestClient(create_app(settings(), kb=kb, agent=agent, index_on_startup=False))
    assert client.get("/api/status").json()["pages"] == 3
    res = client.post("/api/chat", json={"session_id": "abc", "message": "lead scoring?"})
    assert res.status_code == 200 and res.json()["sources"]
    assert client.post("/api/chat", json={"session_id": "abc", "message": "   "}).status_code == 422
    assert "CRM dashboard" in client.get("/api/search", params={"q": "CRM dashboard"}).json()["results"][0]["text"]
    assert "id=\"pip\"" in client.get("/").text


def test_missing_api_key_gives_clear_503():
    kb, _ = make_kb()
    agent = ChatAgent(kb, settings(key=None))
    client = TestClient(create_app(settings(key=None), kb=kb, agent=agent, index_on_startup=False))
    res = client.post("/api/chat", json={"session_id": "x", "message": "hello"})
    assert res.status_code == 503 and "GEMINI_API_KEY" in res.json()["detail"]


class BusyThenOk:
    def __init__(self, failures):
        self.failures, self.models_used = failures, []

    def generate_content(self, model, contents, config):
        from google.genai import errors
        self.models_used.append(model)
        if len(self.models_used) <= self.failures:
            raise errors.ServerError(503, {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}})
        return SimpleNamespace(text="ok")


def test_retries_then_falls_back_to_next_model(monkeypatch):
    monkeypatch.setattr("chatbot.providers.RETRY_DELAYS", (0,))
    kb, _ = make_kb()
    models = BusyThenOk(failures=2)  # primary fails both attempts
    result = ChatAgent(kb, settings(), client=SimpleNamespace(models=models)).chat("s", "hi")
    assert result.reply == "ok" and result.model == "backup-model"
    assert models.models_used == ["fake-model"] * 2 + ["backup-model"]


def test_all_models_busy_gives_friendly_error(monkeypatch):
    monkeypatch.setattr("chatbot.providers.RETRY_DELAYS", (0,))
    kb, _ = make_kb()
    agent = ChatAgent(kb, settings(), client=SimpleNamespace(models=BusyThenOk(failures=99)))
    client = TestClient(create_app(settings(), kb=kb, agent=agent, index_on_startup=False))
    res = client.post("/api/chat", json={"session_id": "x", "message": "hello"})
    assert res.status_code == 502 and "busy" in res.json()["detail"]


def test_timeout_moves_to_next_model(monkeypatch):
    class ReadTimeout(Exception):
        pass

    class SlowThenOk:
        def __init__(self):
            self.models_used = []

        def generate_content(self, model, contents, config):
            self.models_used.append(model)
            if model == "fake-model":
                raise ReadTimeout("slow")
            return SimpleNamespace(text="ok")

    kb, _ = make_kb()
    models = SlowThenOk()
    result = ChatAgent(kb, settings(), client=SimpleNamespace(models=models)).chat("s", "hi")
    assert result.model == "backup-model" and models.models_used == ["fake-model", "backup-model"]


def test_failed_model_is_skipped_on_next_message(monkeypatch):
    monkeypatch.setattr("chatbot.providers.RETRY_DELAYS", (0,))
    kb, _ = make_kb()
    models = BusyThenOk(failures=2)
    agent = ChatAgent(kb, settings(), client=SimpleNamespace(models=models))
    agent.chat("s", "first")
    agent.chat("s", "second")
    assert models.models_used == ["fake-model", "fake-model", "backup-model", "backup-model"]


def test_split_followups_variants():
    from chatbot.agent import split_followups
    assert split_followups("Hi 👋") == ("Hi 👋", [])
    reply, qs = split_followups("Answer.\n\n**Follow-ups:** A one? | B two? | C three? | D four?")
    assert reply == "Answer." and qs == ["A one?", "B two?", "C three?"]


def test_cors_allows_listed_frontend_only():
    import dataclasses
    kb, _ = make_kb()
    cfg = dataclasses.replace(settings(), cors_origins=("https://app.careerlab.test",))
    client = TestClient(create_app(cfg, kb=kb, index_on_startup=False))
    preflight = {"Origin": "https://app.careerlab.test", "Access-Control-Request-Method": "POST",
                 "Access-Control-Request-Headers": "content-type"}
    ok = client.options("/api/chat", headers=preflight)
    assert ok.status_code == 200
    assert ok.headers["access-control-allow-origin"] == "https://app.careerlab.test"
    assert "POST" in ok.headers["access-control-allow-methods"]
    assert "access-control-allow-credentials" not in ok.headers
    res = client.get("/api/status", headers={"Origin": "https://app.careerlab.test"})
    assert res.headers["access-control-allow-origin"] == "https://app.careerlab.test"

    other = client.get("/api/status", headers={"Origin": "https://evil.test"})
    assert "access-control-allow-origin" not in other.headers
    assert client.options("/api/chat", headers={**preflight, "Origin": "https://evil.test"}).status_code == 400


def test_no_cors_origins_means_same_origin_only():
    kb, _ = make_kb()
    client = TestClient(create_app(settings(), kb=kb, index_on_startup=False))
    res = client.get("/api/status", headers={"Origin": "http://localhost:5173"})
    assert "access-control-allow-origin" not in res.headers


def test_cors_origins_setting(monkeypatch):
    from chatbot.config import load_settings
    monkeypatch.delenv("CHATBOT_CORS_ORIGINS", raising=False)
    assert "http://localhost:5173" in load_settings().cors_origins
    monkeypatch.setenv("CHATBOT_CORS_ORIGINS", "https://www.careerlabconsulting.com/, https://staging.example.com")
    assert load_settings().cors_origins == ("https://www.careerlabconsulting.com", "https://staging.example.com")
    monkeypatch.setenv("CHATBOT_CORS_ORIGINS", "")
    assert load_settings().cors_origins == ()
