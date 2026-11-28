"""OpenJev is the first decider; Gemini/rules are the fallback when it is unsure or down."""
import threading

from app import decider, decision
from app.main import engine
from fastapi.testclient import TestClient
from app.main import app

c = TestClient(app)


def fake(case="wifi", team="property_management", conf=0.95, **sig):
    s = {k: 0.02 for k in decider.SIGNALS}
    s.update(sig)
    return {"case": case, "case_conf": conf, "team": team, "team_conf": conf, "signals": s, "ms": 5}


def seed(rid, result):
    key = (rid, 999)
    ev = threading.Event(); ev.set()
    decider._events[key] = ev
    decider._results[key] = result


def setup_function():
    c.post("/api/reset")
    decider._events.clear(); decider._results.clear()


def test_openjev_signal_overrides_regex():
    c.post("/api/message", json={"reservation_id": "R-5003", "text": "I cant get in, the door code doesnt work"})
    seed("R-5003", fake(case="access", safety=0.97))  # OpenJev: safety risk (e.g. night, alone) without a regex keyword
    v = decision.assess(engine, engine.cases["C-001"], "I cant get in, the door code doesnt work", engine.now(), wait=0.1)
    assert v.mode == "emergency" and v.signals["decided_by"]["safety"] == "openjev"


def test_unsure_openjev_falls_back():
    c.post("/api/message", json={"reservation_id": "R-5003", "text": "the wifi is down"})
    seed("R-5003", fake(safety=0.55))  # not confident -> Gemini (disabled in tests) -> rules
    v = decision.assess(engine, engine.cases["C-001"], "the wifi is down", engine.now(), wait=0.1)
    assert v.signals["decided_by"]["safety"] == "rules" and v.mode != "emergency"


def test_openjev_fast_dispatch_creates_tickets_without_llm():
    c.post("/api/message", json={"reservation_id": "R-5003", "text": "the wifi is down"})
    seed("R-5003", fake(team="property_management"))
    case = engine.cases["C-001"]
    res = engine.agent.fast_dispatch("R-5003", case, {"case_id": "C-001", "summary": "x", "tried": "x", "urgency": "high"})
    teams = {engine.tickets[t].team for t in case.tickets}
    assert res["routed_by"] == "openjev" and {"property_management", "technician", "guest_comm"} <= teams


def test_unsure_openjev_leaves_dispatch_to_gemini():
    c.post("/api/message", json={"reservation_id": "R-5003", "text": "the wifi is down"})
    seed("R-5003", fake(conf=0.3))
    assert engine.agent.fast_dispatch("R-5003", engine.cases["C-001"], {"urgency": "high"}) is None


def test_wifi_with_safety_flag_is_not_an_emergency():
    c.post("/api/message", json={"reservation_id": "R-5003", "text": "the wifi is down"})
    seed("R-5003", fake(safety=0.97))
    v = decision.assess(engine, engine.cases["C-001"], "the wifi is down", engine.now(), wait=0.1)
    assert v.mode != "emergency"
