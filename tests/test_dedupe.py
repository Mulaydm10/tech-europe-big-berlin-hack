"""Arbio's own rule: a second report widens the ticket, it does not multiply it."""
from app.engine import Engine


def test_one_team_gets_one_open_ticket_per_case():
    e = Engine()
    rid = next(iter(e.reservations))
    e.guest_message(rid, "the heating is broken")
    case = next(c for c in e.cases.values() if c.reservation_id == rid)
    a, linked_a = e.add_ticket(case, "guest_experience", "reservation",
                               "Approve hotel tonight", "high", 4, "first ask")
    b, linked_b = e.add_ticket(case, "guest_experience", "reservation",
                               "GE approval: hotel or free cancellation", "high", 4, "same ask again")
    assert not linked_a and linked_b, "the second ask should widen the first ticket"
    assert a.id == b.id
    open_ge = [t for t in e.tickets.values()
               if t.team == "guest_experience" and t.status != "done" and case.id in [t.case_id, *t.linked_cases]]
    assert len(open_ge) == 1, f"one case must not hold {len(open_ge)} open guest_experience tickets"
    trail = " ".join(str(h) for h in a.history)
    assert "Also asked" in trail or "linked instead" in trail, trail


def test_different_teams_still_get_their_own_ticket():
    e = Engine()
    rid = next(iter(e.reservations))
    e.guest_message(rid, "the heating is broken")
    case = next(c for c in e.cases.values() if c.reservation_id == rid)
    t1, _ = e.add_ticket(case, "technician", "unit", "Fix the boiler", "high", 4, "fix")
    t2, linked = e.add_ticket(case, "guest_experience", "reservation", "Approve a hotel", "high", 4, "approve")
    assert t1.id != t2.id and not linked, "different teams are different jobs"
