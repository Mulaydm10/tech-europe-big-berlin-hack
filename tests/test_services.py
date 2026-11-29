"""Services are gated by the same degrees of freedom that gate what an agent may say."""
from fastapi.testclient import TestClient

from app import autonomy, services
from app.main import app, engine

c = TestClient(app)


def setup_function():
    c.post("/api/reset")
    c.post("/api/rulebook/reset")
    services.reset()


def _case(rid):
    engine.guest_message(rid, "the heating is broken")
    return next(x for x in engine.cases.values() if x.reservation_id == rid)


def test_a_team_within_its_freedom_books_without_asking():
    rid = next(iter(engine.reservations))
    out = services.call(engine, "supplies.deliver", rid=rid, team="guest_comm",
                        params={"items": "a portable heater and blankets"})
    assert out["ok"] and out["confirmed"] and out["simulated"]
    assert out["reference"].startswith("SUP-")


def test_a_cost_above_petty_cash_waits_for_someone_who_may_approve():
    rid = next(iter(engine.reservations))
    out = services.call(engine, "transport.cab", rid=rid, team="guest_comm",
                        params={"to_label": "Kanalblick 1.2"}, cost_eur=120)
    assert not out["ok"] and out["awaiting_approval"]
    assert out["approver"] in ("Property Management", "Guest Experience", "FinOps")
    assert "being arranged" in out["tell_guest"]


def test_an_agent_that_omits_a_detail_still_gets_a_booking():
    rid = next(iter(engine.reservations))
    for key in ("supplies.deliver", "cleaning.book"):
        out = services.call(engine, key, rid=rid, team="property_management")
        assert out["ok"] and out["confirmed"], f"{key} should not need every field: {out}"


def test_property_management_books_the_cab_itself():
    rid = next(iter(engine.reservations))
    out = services.call(engine, "transport.cab", rid=rid, team="property_management",
                        params={"to_label": "Kanalblick 1.2"})
    assert out["ok"] and out["confirmed"], out


def test_over_the_limit_still_waits():
    rid = next(iter(engine.reservations))
    out = services.call(engine, "technician.callout", rid=rid, team="property_management",
                        params={"trade": "heating"}, cost_eur=900)   # over the 300 limit
    assert not out["ok"] and out["awaiting_approval"]


def test_a_human_releases_a_queued_service_and_it_runs():
    rid = next(iter(engine.reservations))
    queued = services.call(engine, "hotel.book", rid=rid, team="guest_comm")
    assert queued["awaiting_approval"]
    assert len(services.pending()) == 1
    done = c.post(f"/api/services/{queued['order']}/approve", json={"by": "Priya Menon"}).json()
    assert done["ok"] and done["confirmed"]
    assert services.pending() == []


def test_raising_a_card_lets_the_agent_act_alone_next_time():
    rid = next(iter(engine.reservations))
    # a cab is over Guest Communication's petty cash, so it waits
    assert services.call(engine, "transport.cab", rid=rid, team="guest_comm",
                         cost_eur=80)["awaiting_approval"]
    autonomy.edit("guest_comm", "ops", limits={"spend_eur": 100})
    out = services.call(engine, "transport.cab", rid=rid, team="guest_comm", cost_eur=80)
    assert out["ok"] and out["confirmed"], "the card is the dial that makes an agent autonomous"


def test_petty_cash_covers_small_comfort_but_not_a_hotel():
    rid = next(iter(engine.reservations))
    assert services.call(engine, "supplies.deliver", rid=rid, team="guest_comm",
                         params={"items": "towels"})["ok"]
    assert services.call(engine, "hotel.book", rid=rid, team="guest_comm")["awaiting_approval"]


def test_everything_is_marked_simulated():
    rid = next(iter(engine.reservations))
    out = services.call(engine, "cleaning.book", rid=rid, team="property_management",
                        params={"what": "full clean after a messy departure"})
    assert out["simulated"] is True
    assert all(s["simulated"] for s in services.catalogue())


def test_web_search_is_capped_per_turn():
    """A guest is waiting: the agent may compare sources, not keep rewording its query."""
    from app import llm
    from app.agent import Agents

    seen = {"n": 0}

    class Searcher(llm.ToolChat):
        def __init__(self, *a, **k):
            pass

        def step(self):
            seen["n"] += 1
            query = "attempt %d" % seen["n"]
            call = type("C", (), {"name": "web_search", "args": {"query": query}, "id": str(seen["n"])})()
            return type("T", (), {"calls": [call]})()

        def add_results(self, results):
            pass

    rid = next(iter(engine.reservations))
    agents = Agents(engine)
    agents._loop(rid, "concierge", Searcher(), agents._concierge_tool, max_steps=8)
    done = [a for a in engine.activity if a.get("tool") == "web_search"]
    refused = [a for a in engine.activity if a.get("tool") == "search_budget"]
    assert len(done) <= Agents.SEARCH_BUDGET, "%d searches in one turn" % len(done)
    assert refused, "the budget should be recorded when it stops a search"
