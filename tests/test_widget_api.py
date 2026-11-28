"""Guest widget contract: scoped tokens, conversation access, and Concierge handoff."""
import time

from fastapi.testclient import TestClient

from app.main import app
from app.widget_api import issue_guest_token


client = TestClient(app)


def test_guest_can_report_issue_and_read_only_their_conversation(monkeypatch):
    monkeypatch.setenv("FIXFLOW_WIDGET_SECRET", "test-secret-with-at-least-thirty-two-characters")
    monkeypatch.setenv("FIXFLOW_WIDGET_ISSUER_KEY", "trusted-host-only")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    client.post("/api/reset")

    payload = {"reservation_id": "R-5001"}
    assert client.post("/api/widget/tokens", json=payload).status_code == 403
    issued = client.post(
        "/api/widget/tokens", json=payload,
        headers={"X-FixFlow-Issuer-Key": "trusted-host-only"},
    )
    assert issued.status_code == 200
    headers = {"Authorization": f"Bearer {issued.json()['token']}"}

    initial = client.get("/api/widget/R-5001", headers=headers)
    assert initial.status_code == 200
    assert initial.json()["reservation"]["id"] == "R-5001"
    assert "reservations" not in initial.json()  # no operations snapshot
    assert client.get("/api/widget/R-5003", headers=headers).status_code == 401

    response = client.post(
        "/api/widget/R-5001/messages", headers=headers,
        json={"text": "The wifi is not working"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["replies"] and body["messages"][-2]["from"] == "guest"
    assert body["replies"][0]["from"] == "host"
    assert body["replies"][0]["text"]
    unchanged = client.get(f"/api/widget/R-5001?v={body['version']}", headers=headers)
    assert unchanged.json() == {"unchanged": True, "version": body["version"]}


def test_guest_token_and_message_validation(monkeypatch):
    monkeypatch.setenv("FIXFLOW_WIDGET_SECRET", "test-secret-with-at-least-thirty-two-characters")
    token = issue_guest_token("R-5001", expires_at=int(time.time()) - 1)
    assert client.get("/api/widget/R-5001", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    valid = issue_guest_token("R-5001")
    headers = {"Authorization": f"Bearer {valid}"}
    assert client.get("/api/widget/R-5001", headers={"Authorization": "Bearer broken"}).status_code == 401
    assert client.post("/api/widget/R-5001/messages", headers=headers, json={"text": "  "}).status_code == 400
    assert client.post("/api/widget/R-5001/messages", headers=headers, json={"text": "x" * 2001}).status_code == 422
    monkeypatch.delenv("FIXFLOW_WIDGET_SECRET")
    assert client.get("/api/widget/R-5001", headers=headers).status_code == 503
