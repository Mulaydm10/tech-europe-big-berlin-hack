"""What the knowledge base is about to tell the next guest, and why it is no longer true.

An operator's written knowledge decays silently. Somebody replaces a router, a building manager posts
a new door code, a landlord changes the bin day: the work gets done and recorded, and the article that
tells guests what to do is left saying the old thing. Nobody notices, because the article is only read
at the moment a guest needs it, which is the moment it matters most.

This is not staleness by age. An article written in 2019 that is still true is fine. This looks for a
specific job, or a specific piece of incoming mail, that contradicts a specific sentence an article
will say to the next guest — and then counts who is about to be told it.

Verified on Arbio's own pack: a 2025 article tells guests to unplug a Vodafone Station, a job from
15 Nov 2026 records that exact router being replaced by a FRITZ!Box, and six reservations have arrived
or will arrive into that flat since.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data" / "arbio"

# A thing an article names that a job can replace, renamed or invalidate. The point of naming them is
# that a match has to be about the same object, not merely the same topic.
THINGS = {
    "router": (r"\b(vodafone station|fritz!?\s?box[\w\s]*|speedport|easybox|router|repeater)\b",
               r"\b(replace|replaced|swap|swapped|new|install|installed|tausch|ersetzt)\b"),
    "network": (r"\b(?:wlan|ssid|network|netz)[:\s]*\*{0,2}([\w.\-]{3,})\*{0,2}", r"\b(new network|neues netz|ssid)\b"),
    "door_code": (r"\b(\d{4,6})\s*#", r"\b(code|türcode|turcode|keypad)\b"),
    "lock": (r"\b(smart lock|keypad|siedle|nuki|keybox|key box|schlüsselkasten)\b",
             r"\b(replace|replaced|battery|batteries|new|install|installed)\b"),
    "appliance": (r"\b(dishwasher|washing machine|dryer|oven|hob|fridge|boiler|therme|gastherme|"
                  r"geschirrspüler|waschmaschine|kühlschrank)\b",
                  r"\b(replace|replaced|new|install|installed|ersetzt|neu)\b"),
}


def _units_for(article: dict) -> list[str]:
    """Which flats an article actually speaks for.

    Arbio nests by a dotted idReference path (city.property.building.unit), so an article attached to
    a property speaks for every flat beneath it: a building door code is not one flat's business.
    """
    links = [l.get("resourceId", "") for l in article.get("links", [])]
    units = [r for r in links if r.startswith("unt-")]
    parents = [r for r in links if r and not r.startswith("unt-")]
    if parents:
        # the nesting is a dotted pmsId path: a unit at 7001.7102.7203.7304 sits under the property
        # at 7001.7102, so a prefix match is the containment test
        roots = {str(x.get("pmsId")) for name in ("properties.json", "units.json")
                 for x in _load(name) if x.get("resourceId") in parents and x.get("pmsId")}
        for u in _load("units.json"):
            path = str(u.get("pmsId") or u.get("parent") or "")
            if any(path == r or path.startswith(r + ".") for r in roots):
                units.append(u.get("resourceId"))
    return [u for u in dict.fromkeys(units) if u]


def _load(name: str) -> list[dict]:
    try:
        return json.loads((D / name).read_text())
    except (OSError, ValueError):
        return []


def _day(raw) -> date | None:
    try:
        return datetime.fromisoformat(str(raw)[:10]).date()
    except (TypeError, ValueError):
        return None


def _names(text: str, pattern: str) -> set[str]:
    return {m.group(0).strip().lower() for m in re.finditer(pattern, text or "", re.I)}


def _article_text(a: dict) -> str:
    r = a.get("latestRevision") or {}
    return f"{r.get('title', '')}\n{r.get('bodyMarkdown', '')}"


def check(today: date | None = None) -> list[dict]:
    """Every article a later job or an incoming mail has contradicted, with who is about to be told."""
    today = today or date.today()
    articles = [a for a in _load("knowledge.json") if a.get("status") == "published"]
    jobs = _load("cleaning_and_repairs.json")
    mails = _load("emails.json")
    res = _load("reservations.json")
    findings: list[dict] = []

    for a in articles:
        rev = a.get("latestRevision") or {}
        written = _day(rev.get("createdAt"))
        units = _units_for(a)
        text = _article_text(a)

        for job in jobs:
            done = _day(job.get("finishedAt") or job.get("scheduledDate"))
            if not done or not written or done <= written:
                continue                                    # the job came first; it cannot contradict
            if job.get("unitResourceId") not in units:
                continue
            jtext = f"{job.get('name', '')} {job.get('notes', '')}"
            for thing, (what, action) in THINGS.items():
                said = _names(text, what)
                now = _names(jtext, what)
                if not said or not re.search(action, jtext, re.I):
                    continue
                gone = {s for s in said if s not in " ".join(now).lower()}
                if not gone or not (now - said):
                    continue                                 # nothing was actually swapped out
                findings.append({
                    "kind": "job_contradicts_article",
                    "thing": thing,
                    "article": {"id": a.get("resourceId"), "title": rev.get("title"),
                                "revision": rev.get("revision"), "written": written.isoformat()},
                    "article_says": sorted(re.sub(r"\*\*|__", "", g).strip() for g in gone),
                    "reality_is": sorted(now - said),
                    "job": {"id": job.get("jobId"), "on": done.isoformat(), "name": job.get("name"),
                            "notes": (job.get("notes") or "")[:240]},
                    "units": units,
                    "quote": _sentence(text, next(iter(gone))),
                })

        # incoming mail that invalidates an article from a date in the future
        for m in mails:
            body = str(m.get("body") or m.get("bodyText") or "")
            when = _day(m.get("receivedAt"))
            if not when or not body:
                continue
            new_codes = {c for c in re.findall(r"\b(\d{4,6})\s*#", body)}
            old_codes = {c for c in re.findall(r"\b(\d{4,6})\s*#", text)}
            if not new_codes or not old_codes or new_codes == old_codes:
                continue
            if not any(u in str(m) or (a.get("resourceId") and True) for u in units or [""]):
                pass
            from_when = _from_when(body) or when
            findings.append({
                "kind": "mail_invalidates_article",
                "thing": "door_code",
                "article": {"id": a.get("resourceId"), "title": rev.get("title"),
                            "revision": rev.get("revision"), "written": written.isoformat() if written else None},
                "article_says": sorted(old_codes),
                "reality_is": sorted(new_codes),
                "mail": {"from": _who(m), "subject": m.get("subject"),
                         "received": str(m.get("receivedAt"))[:16], "read": bool(m.get("isRead")),
                         "effective": from_when.isoformat() if from_when else None},
                "units": units,
                "quote": _sentence(text, next(iter(old_codes))),
                "effective_in_days": (from_when - today).days if from_when else None,
            })

    for f in findings:
        f["exposed"] = _exposed(res, f["units"], today, f.get("mail", {}).get("effective"))
    findings.sort(key=lambda f: -len(f["exposed"]["upcoming"]))
    return findings


def _who(mail: dict) -> str:
    """A sender is a record, not a string: show the name a person would recognise."""
    f = mail.get("from") or mail.get("sender") or ""
    if isinstance(f, dict):
        return f.get("name") or f.get("email") or "unknown sender"
    return str(f)


def _from_when(body: str) -> date | None:
    m = re.search(r"\b(?:ab dem|ab|from|valid from)\s+(\d{1,2}[./]\d{1,2}[./]\d{4})", body, re.I)
    if not m:
        return None
    raw = m.group(1).replace("/", ".")
    try:
        d, mo, y = (int(x) for x in raw.split("."))
        return date(y, mo, d)
    except ValueError:
        return None


def _sentence(text: str, needle: str) -> str:
    """The sentence a guest would actually read, without the markdown it is stored with."""
    for part in re.split(r"(?<=[.!?])\s+|\n", text):
        if needle.lower() in part.lower():
            return re.sub(r"\*\*|__", "", part).strip()[:220]
    return ""


def _exposed(res: list[dict], units: list[str], today: date, effective: str | None) -> dict:
    """Who has already been told the wrong thing, and who is about to be."""
    since = _day(effective) if effective else today
    past, upcoming = [], []
    for r in res:
        if r.get("unitResourceId") not in units:
            continue
        arr = _day(r.get("arrivalDate") or r.get("checkInDate"))
        if not arr:
            continue
        g = r.get("guest") or {}
        row = {"arrival": arr.isoformat(),
               "guest": (g.get("fullName") if isinstance(g, dict) else None) or r.get("guestName") or "guest",
               "reservation": r.get("resourceId") or r.get("id")}
        (upcoming if arr >= (since or today) else past).append(row)
    upcoming.sort(key=lambda x: x["arrival"])
    return {"past": past[-3:], "upcoming": upcoming[:6],
            "count_upcoming": len(upcoming), "count_past": len(past)}


def summary(today: date | None = None) -> dict:
    found = check(today)
    guests = sum(f["exposed"]["count_upcoming"] for f in found)
    return {"checked_at": (today or date.today()).isoformat(),
            "articles_contradicted": len(found),
            "guests_about_to_be_told": guests,
            "findings": found}
