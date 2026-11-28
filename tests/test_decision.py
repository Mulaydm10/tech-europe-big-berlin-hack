from datetime import timedelta

from fastapi.testclient import TestClient

from app import decision
from app.main import app, engine

c = TestClient(app)


def setup_function():
    c.post("/api/reset")


def msg(rid, text):
    c.post("/api/message", json={"reservation_id": rid, "text": text})


def test_wifi_is_auto():
    msg("R-5003", "my wifi is not working")
    v = c.get("/api/state").json()["verdicts"]["C-001"]
    assert v["mode"] == "auto" and v["can_ground"]


def test_leak_is_emergency_and_top_priority():
    msg("R-5003", "water pouring from the ceiling")
    case = engine.cases["C-001"]
    v = decision.assess(engine, case, "water pouring from the ceiling", engine.now())
    assert v.mode == "emergency" and v.priority == "emergency" and v.score >= 70


def test_asking_for_human_forces_assist():
    msg("R-5003", "wifi broken")
    v = decision.assess(engine, engine.cases["C-001"], "I want to speak to a real person", engine.now())
    assert v.mode == "assist" and not v.should_automate


def test_next_guest_and_vulnerability_raise_score():
    msg("R-5001", "the heating is broken")  # R-5002 (toddler) arrives in ~2 days
    engine.reservations["R-5002"]["check_in"] = engine.now() + timedelta(hours=10)
    v = decision.assess(engine, engine.cases["C-001"], "the heating is broken", engine.now())
    assert any("next guest" in r for r in v.reasons)


def test_skill_and_location_routing():
    name, why = decision.pick_assignee(engine, "technician", "leak", "B-KRZ")
    assert name == "Marco" and "plumbing" in why
    name, _ = decision.pick_assignee(engine, "property_management", "access", "B-SCH")
    assert name == "Sara"


def test_routing_plan_and_watcher():
    from datetime import timedelta
    from app import loops
    msg("R-5003", "There is water leaking from the ceiling!")
    case = engine.cases["C-001"]
    assert case.routing and case.routing["steps"][0]["team"] == "guest_comm"
    tk = next(iter(engine.tickets.values()))
    tk.due = engine.now() - timedelta(minutes=5)
    acted = loops.tick(engine)
    assert any("overdue" in a for a in acted) and any("Watcher" in h["text"] for h in tk.history)


def test_rule_diagnosis_runs_on_self_serve():
    msg("R-5003", "wifi is not working")
    d = engine.cases["C-001"].diagnosis
    assert d and d["rounds"] == 1 and d["hypotheses"]


def test_conflict_detector_finds_double_booking_in_arbio_data(monkeypatch):
    monkeypatch.setenv("FIXFLOW_DATA", "arbio")
    from app.engine import Engine
    e = Engine()
    dbl = [c for c in e.cases.values() if c.type == "double_booking"]
    assert len(dbl) == 1 and any(e.tickets[t].team == "central_ops" for t in dbl[0].tickets)
