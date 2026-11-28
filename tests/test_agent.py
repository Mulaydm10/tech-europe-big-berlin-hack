"""The AI agent loop, driven by a scripted fake model (no network, no key)."""
from fastapi.testclient import TestClient

from app import llm
from app.main import app, engine

c = TestClient(app)


def block_tool(i, name, inp):
    return llm.Call(id=f"tu{i}", name=name, args=inp)


class FakeChats:
    """Stands in for Gemini: every ToolChat.step() pops the next scripted turn (shared across agents)."""
    def __init__(self, script):
        self.script = list(script)
        self.seen = []
        outer = self

        class Chat(llm.ToolChat):
            def add_user(self, text, image_jpeg=None): self.history.append(("user", text))
            def add_model_text(self, text): self.history.append(("model", text))
            def add_results(self, results): self.history.append(("tool", results))
            def step(self):
                outer.seen.append(self.system + "\n" + self.context)
                calls = outer.script.pop(0) if outer.script else []
                return llm.Turn(text="", calls=calls)
        self.Chat = Chat


def run(monkeypatch, script, text, rid="R-5003"):
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    fake = FakeChats(script)
    monkeypatch.setattr(llm, "ToolChat", fake.Chat)
    monkeypatch.setattr(llm, "_ask", lambda *a, **k: None)  # copilot/polish fall back
    c.post("/api/reset")
    r = c.post("/api/message", json={"reservation_id": rid, "text": text})
    assert r.status_code == 200
    return fake, c.get("/api/state").json()


def test_agent_opens_case_tickets_and_replies(monkeypatch):
    script = [
        [block_tool(1, "open_case", {"case_type": "leak", "priority": "emergency", "summary": "ceiling leak"})],
        [block_tool(2, "hand_off_to_dispatch", {"case_id": "C-001", "summary": "ceiling leak", "tried": "nothing, emergency",
                                                "urgency": "emergency"})],
        # dispatcher turn (nested loop shares the fake client)
        [block_tool(3, "create_ticket", {"case_id": "C-001", "team": "technician", "scope": "unit",
                                         "title": "Leak", "priority": "emergency", "due_in_hours": 1, "reason": "water"}),
         block_tool(4, "create_ticket", {"case_id": "C-001", "team": "property_management", "scope": "building",
                                         "title": "Check neighbours", "priority": "high", "due_in_hours": 2, "reason": "upstairs"})],
        [block_tool(5, "done", {"guest_summary": "Plumber within 1h"})],
        # back to concierge
        [block_tool(6, "reply_to_guest", {"text": "A plumber is on the way.", "kind": "escalated"})],
    ]
    fake, s = run(monkeypatch, script, "Water is pouring from the ceiling")
    assert len(s["tickets"]) == 2
    assert s["messages"]["R-5003"][-1]["by"] == "concierge"
    assert {a["agent"] for a in s["activity"]} == {"concierge", "dispatcher"}
    assert s["cases"]["C-001"]["status"] == "escalated"
    sys_text = fake.seen[0]
    assert "Amir Haddad" in sys_text and "PLAYBOOK" in sys_text  # live context + knowledge reach the model


def test_agent_guardrails_dedupe_and_bad_ids(monkeypatch):
    script = [
        [block_tool(1, "open_case", {"case_type": "noise", "priority": "normal", "summary": "party"})],
        [block_tool(2, "hand_off_to_dispatch", {"case_id": "C-404", "summary": "x", "tried": "x", "urgency": "normal"})],
        [block_tool(3, "reply_to_guest", {"text": "On it.", "kind": "info"})],
    ]
    _, s = run(monkeypatch, script, "loud music next door")
    assert s["tickets"] == {}  # bad case id was refused, not crashed
    assert "error" in s["activity"][1]["result"]


def test_checkout_policy_enforced(monkeypatch):
    # R-5001's next guest (R-5002) arrives ~6h after checkout: 5h later must be refused
    script = [
        [block_tool(1, "change_checkout", {"hours_later": 5})],
        [block_tool(2, "reply_to_guest", {"text": "Sorry, not possible.", "kind": "info"})],
    ]
    _, s = run(monkeypatch, script, "Can I leave 5 hours later?", rid="R-5001")
    assert s["activity"][0]["result"]["ok"] is False


def test_model_failure_falls_back_to_rules(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test")

    class Down(llm.ToolChat):
        def add_user(self, *a, **k): pass
        def add_model_text(self, *a): pass
        def step(self): raise RuntimeError("down")
    monkeypatch.setattr(llm, "ToolChat", Down)
    monkeypatch.setattr(llm, "_ask", lambda *a, **k: None)
    c.post("/api/reset")
    c.post("/api/message", json={"reservation_id": "R-5001", "text": "the wifi isn't working"})
    s = c.get("/api/state").json()
    assert "sunny-river-42" in s["messages"]["R-5001"][-1]["text"]


def test_web_search_without_key_is_graceful(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    assert "error" in llm.web_search("Fritzbox 7590 wifi light blinking")
