"""The guided repair loop: ask a few things, know when to stop, hand over with what was tried."""
import os

from fastapi.testclient import TestClient

from app import repair
from app.main import app, engine

os.environ.setdefault("FIXFLOW_WIDGET_SECRET", "a" * 48)
c = TestClient(app)


def _case():
    c.post("/api/reset")
    rid = next(iter(engine.reservations))
    engine.guest_message(rid, "the heating is broken")
    return rid, next(x for x in engine.cases.values() if x.reservation_id == rid)


def test_a_guest_is_never_asked_to_do_something_unsafe():
    _, case = _case()
    repair.plan(case, [
        {"instruction": "Check the thermostat is above 20 degrees", "who": "guest"},
        {"instruction": "Open the boiler cover and check the gas valve", "who": "guest"},
        {"instruction": "Reset the fuse box in the hallway", "who": "guest"},
    ])
    whos = {s["instruction"][:12]: s["who"] for s in case.repair["steps"]}
    assert whos["Check the th"] == "guest"
    assert whos["Open the boi"] == "technician", "a guest must not be sent into a boiler"
    assert whos["Reset the fu"] == "technician", "a guest must not be sent to the fuse box"


def test_one_step_at_a_time_and_never_the_same_one_twice():
    _, case = _case()
    repair.plan(case, [{"instruction": f"Try thing {i}", "who": "guest"} for i in (1, 2, 3)])
    first = repair.next_step(case)
    assert first["n"] == 1
    repair.record(case, 1, "no_change")
    assert repair.next_step(case)["n"] == 2, "it must move on, not repeat step 1"


def test_it_stops_asking_after_three_things():
    _, case = _case()
    repair.plan(case, [{"instruction": f"Try thing {i}", "who": "guest"} for i in range(1, 6)])
    for n in (1, 2):
        assert repair.record(case, n, "no_change")["verdict"] == "guest_can_continue"
    out = repair.record(case, 3, "no_change")
    assert out["verdict"] == "needs_person"
    assert "asked the guest" in out["reason"]


def test_the_guest_can_end_it_themselves():
    _, case = _case()
    repair.plan(case, [{"instruction": f"Try thing {i}", "who": "guest"} for i in (1, 2, 3)])
    repair.record(case, 1, "no_change")
    assert repair.guest_has_had_enough(case, "I already tried that, just send someone please")
    assert repair.verdict(case)["verdict"] == "needs_person"


def test_a_tired_guest_is_not_offered_a_menu():
    _, case = _case()
    rid = case.reservation_id
    repair.plan(case, [{"instruction": f"Try thing {i}", "who": "guest"} for i in (1, 2, 3)])
    repair.guest_has_had_enough(case, "just send someone")
    assert repair.handover_options(engine, case, rid)["ask_the_guest"] is False


def test_a_patient_guest_is_offered_the_choice():
    _, case = _case()
    rid = case.reservation_id
    repair.plan(case, [{"instruction": "Check the thermostat", "who": "guest"},
                       {"instruction": "Replace the pump", "who": "technician"}])
    repair.record(case, 1, "no_change")
    opts = repair.handover_options(engine, case, rid)
    assert opts["ask_the_guest"] is True
    assert any(o["key"] == "we_take_it" for o in opts["options"])


def test_the_ticket_carries_what_the_guest_already_did():
    _, case = _case()
    repair.plan(case, [{"instruction": "Restart the router", "who": "guest"},
                       {"instruction": "Check the line", "who": "technician"}])
    repair.record(case, 1, "no_change", "light stayed red")
    tk, _ = engine.add_ticket(case, "technician", "unit", "Check the line", "high", 4, "escalated")
    trail = " ".join(str(h) for h in tk.history)
    assert "Restart the router" in trail and "light stayed red" in trail
