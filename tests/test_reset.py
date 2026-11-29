"""A reset must not drop a guest mid-conversation, and a failing call must not loop."""
import os

from fastapi.testclient import TestClient

from app import llm
from app.main import app, engine

os.environ.setdefault("FIXFLOW_WIDGET_SECRET", "a" * 48)   # the widget signs guest tokens with this
c = TestClient(app)


def test_reset_keeps_a_live_guest_and_their_words():
    s = c.post("/api/widget/demo-session", json={"name": "Judge"}).json()
    rid = s["reservation_id"]
    h = {"Authorization": f"Bearer {s['token']}"}
    engine.messages[rid].append({"from": "guest", "text": "my heating is off", "at": engine.now().isoformat()})

    c.post("/api/reset")                      # someone presses "Reset demo" mid-conversation

    assert rid in engine.reservations, "a live visitor must survive a demo reset"
    assert any(m["text"] == "my heating is off" for m in engine.messages[rid])
    assert c.get(f"/api/widget/{rid}", headers=h).status_code == 200
    # and the sample world is genuinely reset around them
    assert engine.cases == {} and engine.tickets == {}


def test_the_same_failing_call_is_not_repeated(monkeypatch):
    """The model asking twice for something that does not exist must stop, not spin."""
    from app.agent import Agents

    calls = {"n": 0}

    class Spinner(llm.ToolChat):
        def __init__(self, *a, **k):
            pass

        def step(self):
            calls["n"] += 1
            return type("T", (), {"calls": [type("C", (), {
                "name": "plan_routing", "args": {"case_id": "C-404"}, "id": str(calls["n"])})()]})()

        def add_results(self, results):
            pass

    rid = next(iter(engine.reservations))
    agents = Agents(engine)
    agents._loop(rid, "dispatcher", Spinner(), agents._dispatch_tool, max_steps=8)
    assert calls["n"] <= 2, f"it asked {calls['n']} times for a case that does not exist"
    stopped = [a for a in engine.activity if a.get("tool") == "loop_stopped"]
    assert stopped, "the loop guard should record why it stopped"
