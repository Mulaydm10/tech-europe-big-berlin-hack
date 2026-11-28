"""Interim relief: severity-graded options, relocation only to flats that are really free, held before offered."""
from fastapi.testclient import TestClient

from app import interim
from app.main import app, engine

c = TestClient(app)


def setup_function():
    c.post("/api/reset")


def test_heating_with_vulnerable_guest_offers_heater_and_move():
    c.post("/api/message", json={"reservation_id": "R-5001", "text": "The heating is broken and it's freezing"})
    case = engine.cases["C-001"]
    engine.verdicts[case.id] = {"priority": "urgent", "signals": {"vulnerable": True}}
    p = interim.plan(engine, case)
    assert any("heater" in o for o in p["options"]) and any("move" in o.lower() for o in p["options"])


def test_relocation_only_to_free_flats_and_held_first():
    c.post("/api/message", json={"reservation_id": "R-5003", "text": "There are bed bugs in the bed"})
    cands = interim.relocation_candidates(engine, "R-5003", limit=20)
    for cand in cands:  # every candidate is free for the guest's remaining dates
        r = engine.reservations["R-5003"]
        assert interim._free(engine, cand["unit_id"], engine.now(), r["check_out"], "R-5003")
    if cands:
        res = interim.hold_flat(engine, "R-5003", cands[0]["unit_id"])
        assert res["ok"] and engine.tickets[res["ticket"]].team == "central_ops"
    taken = engine.reservations["R-5001"]["unit_id"]  # occupied flat is refused
    assert not interim.hold_flat(engine, "R-5003", taken)["ok"]
