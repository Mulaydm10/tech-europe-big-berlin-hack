"""OpenJev: the FIRST decider for FixFlow's structured decisions (case type, decision-engine signals, owning team).

OpenJev (APUS-OpenJev 9B, local on the Mac via scratch/openjev/openjev_service.py) picks from fixed options with
probabilities. Accuracy on Arbio's 14 situations (scratch/openjev/eval.py): case type 100%, owning team 93%,
signals 94% (keyword/regex baseline: 64% case type, 86% signals). Gemini is the fallback when OpenJev is
unavailable or not confident; the regex rules are the last resort.

Decisions run in a background thread as soon as a guest message arrives, in parallel with the Concierge's
Gemini call, so they add little latency.
"""
from __future__ import annotations

import os
import threading
import time

import httpx

URL = os.environ.get("OPENJEV_URL", "http://127.0.0.1:8098")
CONF = float(os.environ.get("OPENJEV_MIN_CONFIDENCE", "0.6"))
_results: dict[tuple[str, int], dict] = {}
_events: dict[tuple[str, int], threading.Event] = {}
_newest: dict[str, int] = {}
_gate = threading.Lock()
stats = {"decided": 0, "fallback": 0, "errors": 0, "last_ms": None}


CASES = {  # precise descriptions with examples (v2)
    "wifi": "Wi-Fi or internet does not work (router, password, no connection, outage)",
    "heating": "Heating does not work or the flat is cold (radiators, boiler error, thermostat)",
    "hot_water": "No hot water (cold shower, boiler for water) while heating is not the main issue",
    "access": "Cannot get into the flat or building (door code, keypad, smart lock, key, key box)",
    "leak": "Water leak or flooding (water from the ceiling, pipe burst, water on the floor)",
    "dirty": "Flat not clean or not prepared on arrival (trash, beds not made, missing towels, dirt)",
    "appliance": "Something in the flat is broken (washing machine, oven, fridge, TV, dishwasher)",
    "noise": "Noise or neighbours: complaints, parties, police called because of noise",
    "checkout": "Guest wants to check out later or stay longer on the departure day",
    "early_checkin": "Guest wants to arrive or check in earlier than the check-in time",
    "extension": "Guest wants to extend the stay by more nights or weeks",
    "item_request": "Guest asks for an item (baby cot, travel cot, high chair, iron, extra pillow)",
    "pests": "Insects or pests (bed bugs, bites, cockroaches, mice)",
    "mould": "Mould, damp walls or black spots, possibly with health problems",
    "pets": "Guest asks whether they may bring a pet (dog, cat)",
    "parking": "Parking, garage, garage remote or a parking space",
    "double_booking": "Two bookings for the same flat at the same time, or other people's things in the flat",
    "other": "The guest wants compensation or money back for a PAST stay or an old promise (even if that old "
             "problem was heating or wifi), threatens a review, or anything that fits no other option",
}
TEAMS = {
    "guest_comm": "Guest Communication: answers questions and requests that need no one on site "
                  "(rules, pets, information, simple requests)",
    "property_management": "Property Management: owns problems in the flat or building that need someone local: "
                           "repairs, inspections, mould, pests, noise and neighbours, owners, building management",
    "technician": "Technician: a single urgent repair job (boiler, plumbing, electrics, internet line)",
    "cleaning": "Cleaning partner: cleaning, towels and linen, bringing items like a baby cot, and moving the "
                "cleaning time for late check-out or early check-in",
    "guest_experience": "Guest Experience: compensation, refunds and unhappy guests about a past problem",
    "central_ops": "Central Ops: calendar, availability, extensions, relocations, new bookings and double bookings",
    "finops": "FinOps: payments, deposits and invoices only",
}
SIGNALS = {
    "safety": "Is anyone's health or physical safety at risk right now? Yes for: smoke or gas, a beeping or "
              "broken smoke detector, fire, a water leak near electricity, mould with breathing problems, "
              "someone locked out at night, a child at risk. No for comfort problems like wifi, noise or cleaning.",
    "human": "Does the guest explicitly ask to speak to a person, a manager or to be called? "
             "No if they only ask a question or want an update.",
    "upset": "Is the guest frustrated, worried or under pressure (complaints, chasing for news, an urgent deadline "
             "like an important call, children who cannot sleep, 'not OK')? No if the tone is calm and neutral.",
    "money": "Does the guest ask for money back, a refund, compensation or a discount, or will we likely have to "
             "pay for something (a hotel, a refund of nights, damage)? No if money is only part of a normal booking.",
    "vulnerable": "Is a child, baby, elderly, ill, disabled or pregnant person affected by the problem?",
}


def questions():
    keys = list(CASES)
    half = (len(keys) + 1) // 2
    qs = [{"id": f"case{gi}", "primitive": "choice",
           "instructions": "Classify what the guest needs NOW from an apartment operations team "
                           "(their current request, not the history).",
           "criteria": [{"id": k, "description": CASES[k]} for k in g]
           + [{"id": "_elsewhere", "description": "None of these describes the main problem"}]}
          for gi, g in enumerate([keys[:half], keys[half:]])]
    qs.append({"id": "team", "primitive": "choice",
               "instructions": "Which team should own this case and do the main work?",
               "criteria": [{"id": k, "description": v} for k, v in TEAMS.items()]})
    qs += [{"id": k, "primitive": "noul", "instructions": v} for k, v in SIGNALS.items()]
    return qs


def pick_case(answers):
    best, p = "other", 0.0
    for k in ("case0", "case1"):
        for lbl, prob in answers[k]["probabilities"].items():
            if lbl != "_elsewhere" and prob > p:
                best, p = lbl, prob
    return best, p



PAUSE_FILE = os.environ.get("OPENJEV_PAUSE_FILE", "")  # e.g. set while a live voice model owns the GPU


def paused() -> bool:
    """A real-time voice model on the same GPU (live Haru call) has priority: OpenJev steps aside, Gemini decides."""
    return bool(PAUSE_FILE) and os.path.exists(PAUSE_FILE)


def enabled() -> bool:
    return os.environ.get("OPENJEV", "1") != "0" and not paused()


def _decide(state: str) -> dict | None:
    t0 = time.time()
    r = httpx.post(URL, json={"state": state[-4000:], "questions": questions(), "effort": "high"}, timeout=60).json()
    if "answers" not in r:
        raise RuntimeError(r.get("error"))
    a = r["answers"]
    case, case_p = pick_case(a)
    team = a["team"]["choice"]
    out = {"case": case, "case_conf": case_p, "team": team, "team_conf": a["team"]["probabilities"][team],
           "signals": {k: a[k]["yes_probability"] for k in SIGNALS}, "ms": int((time.time() - t0) * 1000)}
    stats["last_ms"] = out["ms"]
    return out


def prefetch(rid: str, n: int, state: str) -> None:
    """Start OpenJev for message #n of a reservation in the background."""
    if not enabled():
        return
    key = (rid, n)
    if key in _events:
        return
    ev = _events[key] = threading.Event()

    _newest[rid] = n

    def run():
        try:
            with _gate:  # one OpenJev decision at a time; queued older ones are dropped (latest-only)
                if _newest.get(rid) != n:
                    _results[key] = None
                    stats["skipped"] = stats.get("skipped", 0) + 1
                    return
                _results[key] = _decide(state)
            stats["decided"] += 1
        except Exception:  # noqa: BLE001
            stats["errors"] += 1
            _results[key] = None
        finally:
            ev.set()
    threading.Thread(target=run, daemon=True).start()


def get(rid: str, n: int, wait: float = 12.0) -> dict | None:
    ev = _events.get((rid, n))
    if not ev:
        return None
    ev.wait(wait)
    return _results.get((rid, n))


def latest(rid: str, wait: float = 12.0) -> dict | None:
    """Newest decision for this guest; if it isn't ready (or was dropped), the newest finished one."""
    keys = sorted((k for k in _events if k[0] == rid), key=lambda k: k[1], reverse=True)
    if not keys:
        return None
    r = get(*keys[0], wait=wait)
    if r is not None:
        return r
    return next((_results[k] for k in keys[1:] if _events[k].is_set() and _results.get(k)), None)


def signal(d: dict | None, name: str) -> bool | None:
    """OpenJev's yes/no if confident, else None (caller falls back)."""
    if not d:
        return None
    p = d["signals"].get(name)
    if p is None or abs(p - 0.5) < (CONF - 0.5):
        stats["fallback"] += 1
        return None
    return p >= 0.5
