"""The guest and ops endpoints must share one Vonage session and issue separate tokens."""
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import app, video_calls


client = TestClient(app)


def setup_function():
    client.post("/api/reset")


def test_call_start_falls_back_when_vonage_is_unconfigured(monkeypatch):
    monkeypatch.delenv("VONAGE_APPLICATION_ID", raising=False)
    monkeypatch.delenv("VONAGE_PRIVATE_KEY_PATH", raising=False)
    response = client.post("/api/call/start", json={"reservation_id": "R-5001"})
    assert response.status_code == 503
    assert response.json() == {"error": "vonage not configured"}
    assert client.get("/api/state").json()["live_calls"] == []


def test_guest_and_ops_share_session_but_not_token(monkeypatch):
    monkeypatch.setenv("VONAGE_APPLICATION_ID", "test-app")

    class FakeVideo:
        def __init__(self):
            self.created = 0
            self.tokens = 0

        def create_session(self, options):
            self.created += 1
            return SimpleNamespace(session_id="test-session")

        def generate_client_token(self, options):
            assert options.session_id == "test-session"
            self.tokens += 1
            return f"token-{self.tokens}".encode()

    fake = FakeVideo()
    monkeypatch.setattr(video_calls, "_client", lambda: SimpleNamespace(video=fake))

    guest = client.post("/api/call/start", json={"reservation_id": "R-5001"}).json()
    ops = client.post("/api/call/join", json={"reservation_id": "R-5001"}).json()
    repeated = client.post("/api/call/start", json={"reservation_id": "R-5001"}).json()
    assert guest["applicationId"] == "test-app"
    assert {guest["sessionId"], ops["sessionId"], repeated["sessionId"]} == {"test-session"}
    assert len({guest["token"], ops["token"], repeated["token"]}) == 3
    assert fake.created == 1
    assert client.get("/api/state").json()["live_calls"] == ["R-5001"]

    assert client.post("/api/call/end", json={"reservation_id": "R-5001"}).status_code == 200
    assert client.post("/api/call/join", json={"reservation_id": "R-5001"}).status_code == 404
    assert client.get("/api/state").json()["live_calls"] == []
