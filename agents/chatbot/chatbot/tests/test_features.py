"""Lead capture, call booking, fact-checking and hybrid search."""

import dataclasses
import json
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import httpx
from fastapi.testclient import TestClient

from chatbot import factcheck, leads
from chatbot.agent import ChatAgent, _Context, _Tracker, build_action_tools
from chatbot.embeddings import Embedder
from chatbot.knowledge import KnowledgeBase
from chatbot.notify import Notifier
from chatbot.scheduling import upcoming_slots
from chatbot.server import create_app
from chatbot.store import Store
from chatbot.tests.test_agent_and_server import settings
from chatbot.tests.test_knowledge import PAGES, make_kb


def tools_for(visitor_text, store=None, notifier=None, session="s1", cfg=None):
    cfg = cfg or settings()
    store = store or Store(":memory:")
    notifier = notifier or Notifier(cfg, background=False)
    tracker = _Tracker(visitor_text)
    ctx = _Context(store, notifier, cfg, session, "Visitor: hi")
    return {f.__name__: f for f in build_action_tools(ctx, tracker)}, tracker, store


# ----- lead capture (#3) --------------------------------------------------------
def test_lead_scoring_rules():
    full = {"requirement": "chatbot", "email": "a@b.co", "budget": "5 lakh", "timeline": "March", "purchase_intent": "ready"}
    assert leads.score_lead(full)["category"] == "Hot"
    assert leads.score_lead({**full, "budget": None, "timeline": None})["category"] == "Warm"
    assert leads.score_lead({"requirement": "x", "phone": "12"})["category"] == "Disqualified"


def test_save_lead_needs_consent_and_visitor_typed_contact():
    tools, tracker, store = tools_for("I need a chatbot. Email me at riya@acme.in")
    assert tools["save_lead"](consent=False, email="riya@acme.in")["saved"] is False
    # An email that only appeared on a web page (or was invented) is refused.
    refused = tools["save_lead"](consent=True, email="attacker@evil.com", requirement="x")
    assert refused["saved"] is False and "visitor typed" in refused["error"]
    assert tools["save_lead"](consent=True, email="not-an-email")["saved"] is False
    assert store.list_leads() == [] and tracker.events == []


def test_save_lead_creates_then_updates_and_rescores():
    tools, tracker, store = tools_for("Riya here, riya@acme.in, we need an AI agent")
    first = tools["save_lead"](consent=True, name="Riya", email="riya@acme.in", requirement="AI agent")
    assert first["saved"] and first["reference"] == "L-1"
    assert set(first["missing_details"]) == {"budget", "timeline", "purchase_intent"}
    second = tools["save_lead"](consent=True, email="riya@acme.in", budget="10 lakh", timeline="next month",
                                purchase_intent="ready to start")
    assert second["updated"] and second["missing_details"] == []
    [lead] = store.list_leads()
    assert lead["name"] == "Riya" and lead["requirement"] == "AI agent"  # earlier details kept
    assert lead["score"] == 100 and lead["category"] == "Hot"
    assert [e["category"] for e in tracker.events] == ["Nurture", "Hot"]  # 40 points, then 100


# ----- talking to the team = booking a call --------------------------------------
def test_booking_carries_team_request_details_and_notifies_webhook():
    sent = []

    def hook(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200)

    cfg = dataclasses.replace(settings(), webhook_url="https://hooks.test/team")
    notifier = Notifier(cfg, http_client=httpx.Client(transport=httpx.MockTransport(hook)), background=False)
    tools, tracker, store = tools_for("I want to talk to a person, Ravi, +91 98765 43210", notifier=notifier, cfg=cfg)
    slot = tools["get_call_slots"]()["slots"][0]["slot_id"]

    ok = tools["book_call"](slot_id=slot, name="Ravi", consent=True, phone="+91 98765 43210",
                            topic="Custom pricing", summary="Wants custom pricing for a 50-seat team",
                            preferred_channel="whatsapp")
    assert ok["booked"] and ok["reference"] == "C-1" and ok["team_notified"] is True
    assert sent[0]["type"] == "booking" and sent[0]["booking"]["preferred_channel"] == "whatsapp"
    assert "Wants custom pricing" in sent[0]["text"] and "Visitor: hi" in sent[0]["text"]
    [b] = store.list_bookings()
    assert b["notified"] == 1 and b["summary"] == "Wants custom pricing for a 50-seat team"
    assert "Visitor: hi" in b["transcript"]
    assert "request_human_handoff" not in tools


def test_booking_without_notifier_is_saved_but_not_marked_notified():
    tools, _, store = tools_for("Me, me@x.io")
    slot = tools["get_call_slots"]()["slots"][0]["slot_id"]
    result = tools["book_call"](slot_id=slot, name="Me", consent=True, email="me@x.io", preferred_channel="email")
    assert result["booked"] and result["team_notified"] is False
    assert store.list_bookings()[0]["notified"] == 0


def test_old_databases_get_the_new_booking_columns(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE bookings (id INTEGER PRIMARY KEY AUTOINCREMENT, site TEXT NOT NULL, "
                "session_id TEXT NOT NULL, slot_start TEXT NOT NULL, name TEXT NOT NULL, email TEXT, "
                "phone TEXT, topic TEXT, status TEXT NOT NULL DEFAULT 'booked', created_at TEXT NOT NULL)")
    old.execute("INSERT INTO bookings (site, session_id, slot_start, name, created_at) VALUES ('Acme', 's', 'x', 'Old', 'now')")
    old.commit(); old.close()
    [b] = Store(path).list_bookings()
    assert b["name"] == "Old" and b["notified"] == 0 and b["summary"] is None


# ----- call booking (#11) -------------------------------------------------------
def test_slots_are_weekdays_in_hours_and_skip_taken():
    tz = ZoneInfo("Asia/Kolkata")
    friday_evening = datetime(2026, 12, 25, 17, 0, tzinfo=tz)  # a Friday
    slots = upcoming_slots(tz="Asia/Kolkata", hours=(10, 12), minutes=30, taken=set(), now=friday_evening, limit=5)
    starts = [datetime.fromisoformat(s["slot_id"]) for s in slots]
    assert all(s.weekday() < 5 and 10 <= s.hour < 12 for s in starts)
    assert starts[0] == datetime(2026, 12, 28, 10, 0, tzinfo=tz)  # skips the weekend
    taken = {slots[0]["slot_id"]}
    again = upcoming_slots(tz="Asia/Kolkata", hours=(10, 12), minutes=30, taken=taken, now=friday_evening)
    assert again[0]["slot_id"] == slots[1]["slot_id"]


def test_book_call_flow_and_double_booking():
    store = Store(":memory:")
    tools, tracker, _ = tools_for("Book me, Aman, aman@x.io", store=store)
    slots = tools["get_call_slots"]()["slots"]
    assert tools["book_call"](slot_id="2020-01-01T10:00:00+05:30", name="Aman", consent=True, email="aman@x.io")["booked"] is False
    ok = tools["book_call"](slot_id=slots[0]["slot_id"], name="Aman", consent=True, email="aman@x.io", topic="demo")
    assert ok["booked"] and ok["reference"] == "C-1" and tracker.events[-1]["type"] == "call_booked"
    assert tools["book_call"](slot_id=slots[1]["slot_id"], name="Aman", consent=True, email="aman@x.io")["booked"] is False
    # Another visitor can't take the same slot, and no longer sees it.
    other, _, _ = tools_for("Zoe zoe@y.io", store=store, session="s2")
    assert slots[0]["slot_id"] not in [s["slot_id"] for s in other["get_call_slots"]()["slots"]]
    assert other["book_call"](slot_id=slots[0]["slot_id"], name="Zoe", consent=True, email="zoe@y.io")["booked"] is False


# ----- fact checking (#5) -------------------------------------------------------
def test_fact_check_catches_invented_details():
    evidence = "Review within 24-48 business hours. Call +91 870023 6923. info@acme.in. Overhead down 70%."
    good = "Reviews take 24 to 48 business hours 📄. Call +91 870023 6923 or email info@acme.in. 70% less overhead."
    assert factcheck.check_reply(good, evidence).ok
    bad = factcheck.check_reply("It costs $499, a 30% saving; call +1 555 010 9999 or sales@acme.in", evidence)
    assert {f["text"] for f in bad.unsupported} == {"$499", "30%", "+1 555 010 9999", "sales@acme.in"}


class DraftThenFix:
    """First call: a draft with an invented price. Second call (revision): fixed text."""

    def __init__(self):
        self.calls = []

    def generate_content(self, model, contents, config):
        self.calls.append(config)
        if len(self.calls) == 1:
            tools = {fn.__name__: fn for fn in config.tools}
            tools["search_website"]("lead scoring")
            return SimpleNamespace(text="Scored out of 100 ✨ and it costs $499 per month.\nFOLLOWUPS: What is Hot?")
        return SimpleNamespace(text="Leads are scored out of 100 ✨. The website doesn't list prices; the team can confirm.")


def test_agent_revises_unsupported_facts():
    kb, _ = make_kb()
    kb.build()
    models = DraftThenFix()
    result = ChatAgent(kb, settings(), client=SimpleNamespace(models=models), store=Store(":memory:")).chat("s", "pricing?")
    assert "$499" not in result.reply and "doesn't list prices" in result.reply
    assert result.verification == {"confidence": "medium", "facts_checked": 0, "unsupported": [], "revised": True}
    assert result.followups == ["What is Hot?"]
    assert models.calls[1].tools is None  # the revision pass can't call tools


# ----- hybrid search (#4) -------------------------------------------------------
class FakeEmbedClient:
    """Maps words to concept axes, so 'money back' and 'refund' land close together."""
    CONCEPTS = [("refund", "money", "back", "wapas", "paise"), ("lead", "scor", "hot", "warm"),
                ("contact", "email", "call", "touch"), ("crm", "dashboard", "enquir")]

    def __init__(self):
        self.calls = 0

    def vec(self, text):
        t = text.lower()
        return [float(sum(t.count(w) for w in words)) + 0.01 for words in self.CONCEPTS]

    @property
    def models(self):
        return self

    def embed_content(self, model, contents, config):
        self.calls += 1
        return SimpleNamespace(embeddings=[SimpleNamespace(values=self.vec(c)) for c in contents])


def hybrid_kb(store):
    pages = {**PAGES, "/site/refunds.html": "<title>Refunds</title><h2>Refund policy</h2><p>Refunds are issued within 7 days.</p>"}
    pages["/site/index.html"] += '<a href="refunds.html">r</a>'
    client = httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, headers={"content-type": "text/html"}, text=pages[r.url.path])
        if r.url.path in pages else httpx.Response(404)))
    fake = FakeEmbedClient()
    kb = KnowledgeBase(("http://site.test/site/index.html",), http_client=client, crawl_delay=0,
                       embedder=Embedder("fake-embed", store, client=fake))
    return kb, fake


def test_hybrid_search_finds_meaning_without_shared_keywords():
    store = Store(":memory:")
    kb, fake = hybrid_kb(store)
    kb.build()
    assert kb.status()["search"] == "hybrid"
    assert kb.index.search("paise wapas", 3) == []  # keywords alone find nothing (Hinglish)
    assert kb.search("paise wapas", 3)[0][1].title == "Refunds"
    # Rebuilding reuses cached passage vectors: only the query is embedded again.
    before = fake.calls
    kb.build()
    assert fake.calls == before


def test_search_falls_back_to_keywords_when_embeddings_fail():
    class Broken(FakeEmbedClient):
        def embed_content(self, model, contents, config):
            raise RuntimeError("quota")

    kb, _ = make_kb()
    kb.embedder = Embedder("x", Store(":memory:"), client=Broken())
    kb.build()
    assert kb.status()["search"] == "keyword"
    assert kb.search("lead scoring")[0][1].title == "Services"


# ----- admin endpoints ----------------------------------------------------------
def test_admin_endpoints_need_key():
    kb, _ = make_kb()
    store = Store(":memory:")
    agent = ChatAgent(kb, settings(), client=SimpleNamespace(models=None), store=store)
    tools, _, _ = tools_for("x@y.io", store=store)
    tools["save_lead"](consent=True, email="x@y.io", requirement="bot")
    client = TestClient(create_app(settings(), kb=kb, agent=agent, index_on_startup=False))
    assert client.get("/api/admin/leads").status_code == 401
    assert client.get("/api/admin/leads", headers={"X-Admin-Key": "wrong"}).status_code == 401
    ok = client.get("/api/admin/leads", headers={"X-Admin-Key": "admin-secret"})
    assert ok.status_code == 200 and ok.json()["leads"][0]["email"] == "x@y.io"
    assert client.get("/api/admin/bookings", headers={"X-Admin-Key": "admin-secret"}).json() == {"bookings": []}
    assert client.get("/api/admin/handoffs", headers={"X-Admin-Key": "admin-secret"}).status_code == 404


def test_confidence_levels():
    ok, bad = factcheck.FactCheck(checked=[{"kind": "url", "text": "x"}]), factcheck.FactCheck(unsupported=[{}])
    assert factcheck.confidence(ok, used_website=True) == "high"
    assert factcheck.confidence(ok, used_website=False) == "none"  # e.g. confirming the visitor's own budget
    assert factcheck.confidence(factcheck.FactCheck(), used_website=False) == "none"  # e.g. a greeting
    assert factcheck.confidence(factcheck.FactCheck(), used_website=True) == "medium"
    assert factcheck.confidence(bad, used_website=True) == "low"


def test_links_to_indexed_pages_are_not_flagged():
    kb, _ = make_kb()
    kb.build()

    class LinkOnly:
        calls = 0

        def generate_content(self, model, contents, config):
            LinkOnly.calls += 1
            return SimpleNamespace(text="Reach us via http://site.test/site/contact.html 📞")

    result = ChatAgent(kb, settings(), client=SimpleNamespace(models=LinkOnly()), store=Store(":memory:")).chat("s", "hi")
    assert result.verification["unsupported"] == [] and result.verification["revised"] is False
    assert LinkOnly.calls == 1  # no rewrite call spent


def test_action_confirmed_even_if_model_then_fails():
    from google.genai import errors

    class BookThenQuota:
        def generate_content(self, model, contents, config):
            tools = {fn.__name__: fn for fn in config.tools}
            slot = tools["get_call_slots"]()["slots"][0]["slot_id"]
            tools["book_call"](slot_id=slot, name="Asha", consent=True, phone="+91 90000 11111", summary="pricing")
            raise errors.ClientError(429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}})

    kb, _ = make_kb()
    store = Store(":memory:")
    agent = ChatAgent(kb, settings(), client=SimpleNamespace(models=BookThenQuota()), store=store,
                      notifier=Notifier(settings(), background=False))
    result = agent.chat("s", "I'm Asha, a human please, +91 90000 11111")
    assert "reference C-1" in result.reply and result.events[0]["type"] == "call_booked"
    assert len(store.list_bookings()) == 1  # the fallback model's retry didn't duplicate it


def test_lead_confirmation_has_no_website_badge_and_says_team_not_notified():
    seen = {}

    class SaveLead:
        def generate_content(self, model, contents, config):
            tools = {fn.__name__: fn for fn in config.tools}
            seen["result"] = tools["save_lead"](consent=True, name="Neha", email="neha@example.com", budget="1 lakh")
            return SimpleNamespace(text="Thanks Neha! ✨ Your details are saved (L-1).")

    kb, _ = make_kb()
    agent = ChatAgent(kb, settings(), client=SimpleNamespace(models=SaveLead()), store=Store(":memory:"))
    result = agent.chat("s", "yes, I'm Neha, neha@example.com, budget 1 lakh")
    assert seen["result"]["team_notified"] is False
    assert result.verification["confidence"] == "none"  # the chat page shows no website badge


def test_admin_page_is_served_without_data():
    from fastapi.testclient import TestClient
    from chatbot.server import create_app

    kb, _ = make_kb()
    client = TestClient(create_app(settings(), kb=kb, index_on_startup=False))
    page = client.get("/admin")
    assert page.status_code == 200 and "Chatbot inbox" in page.text
    assert "X-Admin-Key" in page.text and "admin-secret" not in page.text  # key is typed by the user, never embedded
