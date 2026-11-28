"""The public mirror: everything readable, nothing writable."""
from fastapi.testclient import TestClient

from app.main import app

c = TestClient(app)

READ = ["/public/ops", "/public/api/state", "/public/api/situations", "/public/api/e2e",
        "/public/api/rulebook", "/public/rulebook", "/public/health", "/public/static/flow.js"]


def test_every_public_route_reads():
    for p in READ:
        assert c.get(p).status_code == 200, p


def test_no_public_route_writes():
    for p in READ:
        for m in ("post", "patch", "delete", "put"):
            assert getattr(c, m)(p).status_code in (404, 405), f"{m.upper()} {p} is not refused"


def test_mirror_serves_the_dashboard_in_read_only_mode():
    html = c.get("/public/ops").text
    assert "window.FIXFLOW_READONLY=true" in html
    assert 'src="/public/static/' in html and 'src="/static/' not in html


def test_mirror_does_not_expose_arbitrary_files():
    assert c.get("/public/static/../main.py").status_code in (404, 400)
    assert c.get("/public/static/ops.html").status_code == 404   # only the two scripts


def test_mirror_payload_matches_the_private_one():
    assert c.get("/public/api/state").json()["version"] == c.get("/api/state").json()["version"]
    assert c.get("/public/rulebook").json()["read_only"] is True
