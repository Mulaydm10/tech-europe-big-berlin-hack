"""Ticket worker: calls the owner, records the commitment, tells the guest, retries/re-routes (fake Vonage)."""
from fastapi.testclient import TestClient

from app import logistics, loops, phone, ticket_worker
from app.main import app, engine

c = TestClient(app)


def setup_function():
    c.post("/api/reset")
    ticket_worker.jobs.clear(); logistics.briefs.clear(); logistics.live_guest_calls.clear()


def _setup(monkeypatch, people=("Marco", "Yusuf")):
    monkeypatch.setattr(logistics, "contacts", lambda: {p: "+491700000000" for p in people})
    monkeypatch.setattr(phone, "configured", lambda: True)

    async def fake_say(text, lang, cache=False):
        return [{"action": "talk", "text": text}]
    monkeypatch.setattr(phone, "say", fake_say)
    calls = []
    monkeypatch.setattr(logistics, "_post_call", lambda body: calls.append(body) or {"http": 201, "status": "started", "uuid": "u"})
    c.post("/api/message", json={"reservation_id": "R-5003", "text": "The heating is broken and it's freezing"})
    c.post("/api/message", json={"reservation_id": "R-5003", "text": "no"})
    c.post("/api/message", json={"reservation_id": "R-5003", "text": "still nothing"})
    tk = next(t for t in engine.tickets.values() if t.team == "technician")
    tk.assignee = people[0]
    return tk, calls


def test_worker_calls_owner_and_records_eta(monkeypatch):
    tk, calls = _setup(monkeypatch)
    r = ticket_worker.work(engine, tk.id)
    assert r["ok"] and calls and any(a.get("action") == "input" for a in calls[0]["ncco"])
    out = c.post(f"/api/phone/work/{r['token']}", json={"speech": {"results": [{"text": "I can be there at 4 pm today"}]}}).json()
    assert "on the ticket" in out[0]["text"]
    assert tk.status == "in_progress" and tk.due.strftime("%H:%M") == "16:00"
    assert "today at 16:00" in engine.messages["R-5003"][-1]["text"]  # guest told the confirmed time


def test_surcharge_goes_to_approval_not_to_the_guest(monkeypatch):
    tk, _ = _setup(monkeypatch)
    r = ticket_worker.work(engine, tk.id)
    c.post(f"/api/phone/work/{r['token']}", json={"speech": {"results": [{"text": "Today 16:00 but with 180 euro weekend surcharge"}]}})
    last = engine.messages["R-5003"][-1]["text"]
    assert "confirming the details" in last and "180" not in last
    assert any("needs approval" in h["text"] for h in tk.history)


def test_no_answer_retries_then_reroutes(monkeypatch):
    tk, calls = _setup(monkeypatch)
    r1 = ticket_worker.work(engine, tk.id)
    ticket_worker.no_answer(engine, r1["token"], "unanswered")
    assert ticket_worker._state(tk)["status"] == "retry"
    r2 = ticket_worker.work(engine, tk.id)
    ticket_worker.no_answer(engine, r2["token"], "unanswered")
    assert tk.assignee != "Marco"  # moved to the next person on duty
    assert any("Re-routed" in h["text"] for h in tk.history)


def test_watcher_starts_work_automatically(monkeypatch):
    tk, calls = _setup(monkeypatch)
    started = []
    monkeypatch.setattr(ticket_worker, "work", lambda e, tid, why="": started.append(tid) or {"ok": True})
    loops.tick(engine)
    import time
    for _ in range(50):
        if started:
            break
        time.sleep(0.01)
    assert tk.id in started
