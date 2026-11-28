"""The guest and ops endpoints must share one Vonage session and issue separate tokens."""
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app import vonage_video
from app.main import app, video_calls


client = TestClient(app)


def setup_function():
    client.post("/api/reset")


def test_call_start_falls_back_when_vonage_is_unconfigured(monkeypatch, tmp_path):
    monkeypatch.delenv("VONAGE_APPLICATION_ID", raising=False)
    monkeypatch.delenv("VONAGE_PRIVATE_KEY_PATH", raising=False)
    monkeypatch.setattr(vonage_video, "ENV_FILE", tmp_path / "absent.env")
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


def test_vonage_sdk_signs_distinct_publisher_tokens_without_network(monkeypatch, tmp_path):
    """Exercise the actual SDK/auth path while replacing only the network session call."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from vonage_video.video import Video

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_key = tmp_path / "private.key"
    private_key.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    monkeypatch.delenv("VONAGE_APPLICATION_ID", raising=False)
    monkeypatch.delenv("VONAGE_PRIVATE_KEY_PATH", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("VONAGE_APPLICATION_ID=11111111-1111-1111-1111-111111111111\n"
                        "VONAGE_PRIVATE_KEY_PATH=private.key\n")
    monkeypatch.setattr(vonage_video, "ENV_FILE", env_file)
    monkeypatch.setattr(Video, "create_session", lambda self, options=None: SimpleNamespace(session_id="test-session"))

    guest = client.post("/api/call/start", json={"reservation_id": "R-5001"})
    ops = client.post("/api/call/join", json={"reservation_id": "R-5001"})
    assert guest.status_code == ops.status_code == 200
    assert guest.json()["sessionId"] == ops.json()["sessionId"] == "test-session"
    assert guest.json()["token"] != ops.json()["token"]
    assert len(guest.json()["token"].split(".")) == 3


def test_ops_join_logs_handoff(monkeypatch):
    monkeypatch.setenv("VONAGE_APPLICATION_ID", "test-app")
    fake = SimpleNamespace(create_session=lambda options: SimpleNamespace(session_id="s"),
                           generate_client_token=lambda options: b"t")
    monkeypatch.setattr(video_calls, "_client", lambda: SimpleNamespace(video=fake))
    client.post("/api/call/start", json={"reservation_id": "R-5001"})
    client.post("/api/call/join", json={"reservation_id": "R-5001"})
    acts = client.get("/api/state").json()["activity"]
    assert acts[-1]["agent"] == "human" and acts[-1]["tool"] == "joined_call"
