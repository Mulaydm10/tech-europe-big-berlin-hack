"""Brief-then-merge logistics and the SMS video invite, with Vonage faked (no real calls/SMS)."""
import time

from fastapi.testclient import TestClient

from app import logistics, phone, video_invite
from app.main import app, engine

c = TestClient(app)


def setup_function():
    c.post("/api/reset")
    logistics.briefs.clear(); logistics.live_guest_calls.clear()


def _ticket(monkeypatch, person="Marco"):
    c.post("/api/message", json={"reservation_id": "R-5003", "text": "water is leaking from the ceiling"})
    tk = next(iter(engine.tickets.values()))
    tk.assignee = person
    monkeypatch.setattr(logistics, "contacts", lambda: {person: "+491700000000"})
    monkeypatch.setattr(phone, "configured", lambda: True)

    async def fake_say(text, lang, cache=False):
        return [{"action": "talk", "text": text}]
    monkeypatch.setattr(phone, "say", fake_say)
    sent = {}
    monkeypatch.setattr(logistics, "_post_call", lambda body: sent.update(body=body) or {"http": 201, "status": "started", "uuid": "colleague-leg"})
    return tk, sent


def test_brief_call_goes_to_the_ticket_owner_with_a_brief(monkeypatch):
    tk, sent = _ticket(monkeypatch)
    logistics.live_guest_calls["R-5003"] = "guest-leg"
    r = c.post(f"/api/tickets/{tk.id}/call-owner").json()
    assert r["ok"] and r["person"] == "Marco"
    assert sent["body"]["to"][0]["number"] == "491700000000"
    assert any(a["action"] == "input" for a in sent["body"]["ncco"])  # asks "shall I connect you?"
    assert any("called Marco" in h["text"] for h in tk.history)


def test_yes_merges_guest_and_colleague(monkeypatch):
    tk, _ = _ticket(monkeypatch)
    logistics.live_guest_calls["R-5003"] = "guest-leg"
    moved = {}
    monkeypatch.setattr(phone, "transfer", lambda uuid, ncco: moved.update(uuid=uuid, ncco=ncco) or 204)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    token = c.post(f"/api/tickets/{tk.id}/call-owner").json()["token"]
    ncco = c.post(f"/api/phone/brief/{token}", json={"speech": {"results": [{"text": "yes please"}]}}).json()
    assert ncco[-1] == {"action": "conversation", "name": "fixflow-R-5003", "startOnEnter": True}
    for _ in range(50):
        if moved:
            break
        time.sleep(0.01)
    assert moved["uuid"] == "guest-leg" and moved["ncco"][0]["name"] == "fixflow-R-5003"
    assert "connecting you with Marco" in engine.messages["R-5003"][-1]["text"]


def test_no_number_is_reported_not_called(monkeypatch):
    c.post("/api/message", json={"reservation_id": "R-5003", "text": "water is leaking from the ceiling"})
    tk = next(iter(engine.tickets.values()))
    monkeypatch.setattr(logistics, "contacts", lambda: {})
    assert "no phone number" in c.post(f"/api/tickets/{tk.id}/call-owner").json()["error"]


def test_video_invite_link_is_scoped_and_expires(monkeypatch):
    monkeypatch.setattr(video_invite, "send_sms", lambda to, text: {"ok": True, "text": text})
    r = c.post("/api/video/invite", json={"reservation_id": "R-5001", "phone": "+491700000000"}).json()
    token = r["link"].rsplit("/", 1)[1]
    assert r["ok"] and c.get(f"/api/phone/v/{token}").status_code == 200
    assert c.get("/api/phone/v/not-a-token").status_code == 404
    video_invite.invites[token]["created"] -= video_invite.TTL + 1
    assert c.get(f"/api/phone/v/{token}").status_code == 404
