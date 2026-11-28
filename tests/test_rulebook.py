"""Playbook Ledger + team profile cards: provenance, enforcement, scoping, amendments, payment gate."""
from fastapi.testclient import TestClient

from app import autonomy, ledger
from app.main import app, engine

c = TestClient(app)


def setup_function():
    c.post("/api/reset")
    c.post("/api/rulebook/reset")


# ---------------------------------------------------------------- the ledger
def test_every_rule_quote_is_verbatim_in_its_source():
    """The anti-hallucination guarantee: no rule may carry a quote that is not in the document."""
    import json
    import re
    from pathlib import Path
    root = Path(ledger.ROOT)
    how = (root / "research" / "HOW_WE_WORK.md").read_text()
    know = " ".join(k["latestRevision"]["bodyMarkdown"] + " " + k["latestRevision"]["title"]
                    for k in json.loads((root / "data" / "arbio" / "knowledge.json").read_text()))
    norm = lambda s: re.sub(r"\s+", " ", s).strip().lower()
    hay = norm(how) + " " + norm(know)
    for r in ledger.extract()["rules"]:
        assert norm(r["source"]["quote"])[:120] in hay, f"{r['id']} quote not found in any source"


def test_arbios_own_contradictions_are_held_not_resolved():
    rules = ledger.extract()["rules"]
    notes = " ".join(r.get("note") or "" for r in rules if r["status"] == "contested").lower()
    assert "free or paid" in notes            # early check-in
    assert "who assigns a repair job" in notes  # repairs
    assert "stays blocked" in notes             # relocation
    assert ledger.extract()["counts"]["gap"] > 0


def test_internal_ambiguity_does_not_block_the_guest():
    assert ledger.open_question("appliance", scope="internal") is not None
    assert ledger.open_question("appliance", scope="guest") is None
    assert ledger.open_question("early_checkin", scope="guest") is not None  # guest-facing one does block


# ---------------------------------------------------------------- the cards
def test_cards_cite_arbios_own_words():
    cards = autonomy.cards()
    gc = cards["guest_comm"]
    assert "commit_money" in gc["may_not"] and "answer" in gc["may"]
    assert cards["technician"]["may_not"].count("commit_money")   # Arbio: technicians promise nothing
    assert cards["guest_experience"]["limits"]["compensation_eur"] > 0
    assert any("quote" in s for s in (gc.get("sources") or {}).values())


def test_gate_blocks_and_names_who_may_instead():
    v = autonomy.check("guest_comm", "commit_money", amount=180)
    assert not v["allowed"] and v["escalate_to"] == "Guest Experience"
    assert autonomy.check("guest_experience", "commit_money", amount=180)["allowed"]
    assert not autonomy.check("property_management", "approve_spend", amount=5000)["allowed"]
    assert autonomy.check("property_management", "approve_spend", amount=100)["allowed"]


def test_a_human_edit_changes_the_next_decision():
    assert not autonomy.check("guest_comm", "commit_money", amount=50)["allowed"]
    r = c.patch("/api/rulebook/teams/guest_comm",
                json={"by": "ops", "may": ["answer", "guide", "apply_policy", "dispatch", "commit_money"],
                      "may_not": [], "limits": {"compensation_eur": 100}})
    assert r.status_code == 200 and r.json()["card"]["edited"]
    assert autonomy.check("guest_comm", "commit_money", amount=50)["allowed"]
    assert not autonomy.check("guest_comm", "commit_money", amount=150)["allowed"]  # still bounded


def test_outgoing_promises_are_screened():
    assert not autonomy.screen_reply("A technician will be there at 16:00 today.")["ok"]
    assert not autonomy.screen_reply("We will refund you the two nights.")["ok"]
    assert autonomy.screen_reply("Our local team is arranging it; I'll update you as soon as it is confirmed.")["ok"]


def test_an_answer_settles_the_rule_and_clears_the_debt():
    q = ledger.open_question("early_checkin", scope="guest")
    ledger.blocked("C-001", q["id"])
    assert ledger.view()["counts"]["debt_cases"] == 1
    r = c.post(f"/api/rulebook/rules/{q['id']}/amend", json={"answer": "Early check-in is free.", "by": "Namanh"})
    assert r.status_code == 200
    assert ledger.open_question("early_checkin", scope="guest") is None   # no longer blocks
    assert ledger.view()["counts"]["debt_cases"] == 0
    assert ledger.view()["counts"]["amended"] == 1


# ---------------------------------------------------------------- payment & access gate
def test_payment_gate_is_narrow(monkeypatch):
    from datetime import timedelta
    rid = next(iter(engine.reservations))
    r = engine.reservations[rid]
    r.update(payment="pending", paid=0.0, price=1001.9,
             check_in=engine.now() - timedelta(days=2), check_out=engine.now() + timedelta(days=2))
    assert not autonomy.payment_gate(engine, rid)["allowed"]
    r["payment"] = "awaiting_charge"                      # normal charge-at-check-in
    assert autonomy.payment_gate(engine, rid)["allowed"]
    r.update(payment="pending", paid=400.0)               # part-paid is not the trap
    assert autonomy.payment_gate(engine, rid)["allowed"]


def test_reply_granting_stay_is_gated_even_without_a_case(monkeypatch):
    """Arjun asks to extend and no case is opened: the gate must still stop the confirmation."""
    from datetime import timedelta
    rid = next(iter(engine.reservations))
    engine.reservations[rid].update(payment="pending", paid=0.0, price=1001.9,
                                    check_in=engine.now() - timedelta(days=2),
                                    check_out=engine.now() + timedelta(days=2))
    v = autonomy.screen_reply("Good news, your stay is extended by a week.", engine=engine, rid=rid)
    assert not v["ok"] and v["capability"] == "grant_access" and v["decider"] == "FinOps"
    ok = autonomy.screen_reply("Our reservations team is checking it and will confirm.", engine=engine, rid=rid)
    assert ok["ok"]
