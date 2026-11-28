"""Smoke tests for the demo paths. Run without ANTHROPIC_API_KEY: the rule engine must carry them."""
import os

os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("GOOGLE_API_KEY", None)
os.environ.pop("GRADIUM_API_KEY", None)
os.environ.pop("TAVILY_API_KEY", None)

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app, engine  # noqa: E402

c = TestClient(app)


def msg(rid, text):
    r = c.post("/api/message", json={"reservation_id": rid, "text": text})
    assert r.status_code == 200
    return r.json()["replies"]


def setup_function():
    c.post("/api/reset")


def test_health_and_ui():
    assert c.get("/api/health").json() == {"ok": True}
    assert "FixFlow" in c.get("/").text


def test_wifi_solved_without_human():
    replies = msg("R-5001", "Hi, the wifi isn't working")
    assert "sunny-river-42" in replies[0]["text"]
    msg("R-5001", "It works now, thanks!")
    s = c.get("/api/state").json()
    assert s["stats"]["resolved_without_human"] == 1 and s["tickets"] == {}


def test_wifi_escalates_after_self_serve_and_due_moves_for_next_guest():
    msg("R-5001", "wifi not working")
    msg("R-5001", "no")
    msg("R-5001", "still nothing")
    tickets = list(c.get("/api/state").json()["tickets"].values())
    assert len(tickets) == 1 and tickets[0]["team"] == "technician" and tickets[0]["scope"] == "unit"


def test_leak_is_emergency_and_opens_building_ticket():
    replies = msg("R-5003", "There is water leaking from the ceiling!")
    assert replies[0]["tag"] == "safety"
    teams = {(t["team"], t["scope"]) for t in c.get("/api/state").json()["tickets"].values()}
    assert ("technician", "unit") in teams and ("property_management", "building") in teams


def test_duplicate_building_problem_is_linked_not_duplicated():
    msg("R-5001", "Loud party music from the neighbours")
    msg("R-5003", "the neighbours are so noisy")
    tickets = list(c.get("/api/state").json()["tickets"].values())
    assert len(tickets) == 1 and len(tickets[0]["linked_cases"]) == 2


def test_chase_raises_priority_and_schedules_call():
    msg("R-5003", "The apartment is dirty, hair in the shower")
    msg("R-5003", "Still waiting, nobody came")
    tickets = list(c.get("/api/state").json()["tickets"].values())
    assert any(t["team"] == "guest_comm" for t in tickets)
    assert all(t["priority"] == "urgent" for t in tickets if t["team"] == "cleaning")


def test_team_done_closes_case_and_tells_guest():
    msg("R-5004", "The washing machine is broken")
    msg("R-5004", "no")
    tid = next(iter(engine.tickets))
    c.post(f"/api/tickets/{tid}/status", json={"status": "in_progress"})
    c.post(f"/api/tickets/{tid}/status", json={"status": "done"})
    s = c.get("/api/state").json()
    assert all(x["status"] == "resolved" for x in s["cases"].values())
    assert "fixed" in s["messages"]["R-5004"][-1]["text"]


def test_late_checkout_auto_approved_when_gap_allows():
    msg("R-5004", "Can I have a late checkout?")
    s = c.get("/api/state").json()
    assert s["stats"]["resolved_without_human"] == 1 and s["tickets"] == {}


def test_copilot_has_next_move():
    msg("R-5001", "the heating is broken")
    cid = next(iter(engine.cases))
    cp = c.get(f"/api/cases/{cid}/copilot").json()
    assert cp["next_step"] and cp["suggested_reply"] and "Door" in cp["facts"]


def test_voice_endpoints_fall_back_without_gradium(monkeypatch):
    monkeypatch.delenv("GRADIUM_API_KEY", raising=False)
    assert c.post("/api/tts", json={"text": "hi"}).status_code == 503
    assert c.post("/api/stt", content=b"x" * 3000).status_code == 503


def test_human_can_reply_from_dashboard():
    r = c.post("/api/conversations/R-5001/reply", json={"text": "Hi, Julia here, I'm on it.", "by": "Julia"})
    assert r.status_code == 200
    assert c.get("/api/state").json()["messages"]["R-5001"][-1]["by"] == "Julia"
