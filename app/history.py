"""What this flat has already been through: Arbio's own job history as a diagnostic prior.

Everyone can web-search a boiler error. Nobody else in the room has these 99 jobs, which say what
actually broke in *this* apartment, how often, who fixed it and what they wrote down afterwards.

A flat that threw the same fault three times in six months does not have a mystery, it has a pattern,
and the second guest to report it should not be walked through the same first-time checks. So before
the agents start guessing, they get told: this has happened here before, this is what was done, this
is what the technician said, and this is how long it lasted before it came back.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JOBS = ROOT / "data" / "arbio" / "cleaning_and_repairs.json"

# A job's name is free text, so map it to the case types the agents reason in.
SIGNS: dict[str, tuple[str, ...]] = {
    "heating": ("heating", "radiator", "boiler", "therme", "gastherme", "warm", "thermostat", "f.28", "f28"),
    "hot_water": ("hot water", "warmwasser", "boiler", "therme", "water heater"),
    "wifi": ("wifi", "wi-fi", "internet", "router", "fritz", "connection"),
    "leak": ("leak", "water damage", "pipe", "burst", "drip", "flood", "siphon", "wasserschaden"),
    "mould": ("mould", "mold", "schimmel", "damp", "dehumidifier", "humidity"),
    "pests": ("pest", "cockroach", "bed bug", "bedbug", "mice", "rats", "insect", "schädling"),
    "access": ("lock", "key", "keypad", "smart lock", "battery", "door", "schloss", "cylinder"),
    "appliance": ("dishwasher", "washing machine", "oven", "hob", "fridge", "freezer", "microwave",
                  "dryer", "kettle", "tv", "appliance", "geschirrspüler", "waschmaschine"),
    "dirty": ("extra cleaning", "deep clean", "re-clean", "reclean", "stain", "rubbish", "housekeeping"),
    "noise": ("noise", "soundproof", "window seal", "lärm"),
}
ROUTINE = ("departure clean", "standard clean", "checkout clean", "turnover", "linen change")

_jobs: list[dict] | None = None


def _load() -> list[dict]:
    global _jobs
    if _jobs is None:
        try:
            _jobs = json.loads(JOBS.read_text())
        except (OSError, ValueError):
            _jobs = []
    return _jobs or []


def _when(job: dict) -> date | None:
    raw = job.get("finishedAt") or job.get("scheduledDate")
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw)[:10]).date()
    except ValueError:
        return None


def _types(job: dict) -> set[str]:
    text = f"{job.get('name', '')} {job.get('notes', '')}".lower()
    if any(r in text for r in ROUTINE) and job.get("department") == "housekeeping":
        return set()                      # a turnover clean is not a fault
    return {t for t, words in SIGNS.items() if any(w in text for w in words)}


def _codes(text: str) -> list[str]:
    """Fault codes a technician wrote down, so a guest reporting F.28 meets its own history."""
    return sorted({m.group(0).upper().replace(" ", "")
                   for m in re.finditer(r"\b[EF]\s?\.?\s?\d{1,3}\b", text or "", re.I)})


def for_unit(unit_id: str, case_type: str | None = None, limit: int = 6) -> list[dict]:
    """Past jobs on this apartment, newest first, narrowed to the kind of problem when we know it."""
    out = []
    for j in _load():
        if j.get("unitResourceId") != unit_id:
            continue
        kinds = _types(j)
        if not kinds:
            continue
        if case_type and case_type not in kinds:
            continue
        out.append({
            "when": _when(j), "name": j.get("name", ""), "notes": (j.get("notes") or "")[:300],
            "department": j.get("department"), "status": j.get("status"),
            "kinds": sorted(kinds), "codes": _codes(f"{j.get('name', '')} {j.get('notes', '')}"),
            "job_id": j.get("jobId"),
        })
    out.sort(key=lambda x: x["when"] or date.min, reverse=True)
    return out[:limit]


def prior(engine, unit_id: str, case_type: str | None, today: date | None = None) -> dict | None:
    """The one paragraph the agents should read before they start guessing.

    Returns None when there is nothing worth saying, so a flat with a clean history adds no noise.
    """
    jobs = for_unit(unit_id, case_type, limit=8)
    if not jobs:
        return None
    today = today or (engine.now().date() if engine else date.today())
    dated = [j for j in jobs if j["when"]]
    recent = [j for j in dated if (today - j["when"]).days <= 365]
    if not recent and not jobs:
        return None

    codes = Counter(c for j in jobs for c in j["codes"])
    last = dated[0] if dated else None
    gap_days = (today - last["when"]).days if last else None
    repeats = len(recent)

    lines = []
    if last:
        lines.append(f"{last['name']} on {last['when']:%d %b %Y}"
                     + (f", {gap_days} days ago" if gap_days is not None else ""))
    if repeats >= 2:
        lines.append(f"{repeats} jobs of this kind on this flat in the last year"
                     + (" - this is a repeat, not a first occurrence" if repeats >= 3 else ""))
    if codes:
        code, n = codes.most_common(1)[0]
        lines.append(f"fault code {code} recorded before" + (f", {n} times" if n > 1 else ""))
    notes = [j["notes"] for j in jobs if j["notes"]][:2]
    if notes:
        lines.append("what was written down: " + " | ".join(n[:160] for n in notes))

    return {
        "unit_id": unit_id,
        "case_type": case_type,
        "jobs": [{**j, "when": j["when"].isoformat() if j["when"] else None} for j in jobs],
        "repeats_this_year": repeats,
        "days_since_last": gap_days,
        "codes_seen": [c for c, _ in codes.most_common(3)],
        "is_recurring": repeats >= 2,
        "summary": "; ".join(lines),
        "use_it": ("This flat has a history with this. Do not walk the guest through first-time "
                   "checks that were already done here: say what is known, test what is different, "
                   "and if it keeps coming back say so plainly and get it fixed properly."),
    }


def building_prior(building_id: str, case_type: str | None, units: dict) -> dict | None:
    """The same question asked of the building: several flats with one fault is one fault."""
    ids = [u for u, v in units.items() if v.get("building_id") == building_id]
    hits = {u: for_unit(u, case_type, limit=3) for u in ids}
    hits = {u: v for u, v in hits.items() if v}
    if len(hits) < 2:
        return None
    return {"building_id": building_id, "units_affected": len(hits),
            "summary": f"{len(hits)} flats in this building have had this kind of job before",
            "units": {u: [j["name"] for j in v] for u, v in hits.items()}}
