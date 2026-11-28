"""Playbook Ledger: Arbio's rules as records that carry their own source, and that can hold a contradiction.

Arbio's brief: "What we do not have is the knowledge of what to do in a case... That lives in people's heads.
Building that knowledge is part of the work. Call it an ontology, a rule set, a playbook, whatever fits."

Every rule is {IF, THEN, BECAUSE, source{doc, section, verbatim quote}, status}. The quote is string-matched
back to the source document: a rule whose quote is not found verbatim is REJECTED, so a hallucinated rule
cannot enter the ledger. Status is one of:

  settled   - one clear instruction in the documents
  contested - the documents disagree, or Arbio marked it unsettled; FixFlow must NOT guess
  stale     - the source says the guide is old, or the knowledge entry predates a known change
  gap       - Arbio states there is no written process ("Not covered here")

At runtime, a case that touches a contested/gap rule puts the decision engine into "assist": the AI takes the
reversible action, asks the named decider both options with their consequences, and stores the answer as an
amendment with provenance. Rule debt counts how many cases each open rule has blocked.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOW = ROOT / "research" / "HOW_WE_WORK.md"
CACHE = ROOT / "data" / "playbook_ledger.json"
AMEND = ROOT / "data" / "ledger_amendments.json"   # answers given by deciders (kept out of the extraction cache)

# Arbio's own words that mark a rule as not settled / old / absent
CONTESTED_MARKS = [
    (r"[Oo]ur pages disagree on ([^.]+)", "contested"),
    (r"our own pages disagree on ([^.]+)", "contested"),
    (r"\*\*Not settled:\*\*\s*([^\n]+)", "contested"),
    (r"This process is (?:new and some limits are not set yet|not fully written down yet)", "gap"),
    (r"(?:This guide|Our step by step guide[^.]*) is old(?:er than the others)?", "stale"),
]
CASE_WORDS = {
    "checkout": ["check out late", "late check-out", "late checkout"],
    "early_checkin": ["check in early", "early check-in"],
    "extension": ["stay longer", "extension"],
    "parking": ["parking space", "garage"],
    "item_request": ["baby cot", "another item"],
    "access": ["cannot get into the flat", "cannot get in", "backup key", "locksmith"],
    "appliance": ["something in the flat is broken", "repair job"],
    "wifi": ["wifi does not work", "wifi"],
    "dirty": ["not clean when the guest arrives", "cleaning partner decides"],
    "double_booking": ["move to another flat", "double booking"],
    "leak": ["building emergency", "leaks", "no heating or hot water for the building"],
    "heating": ["building emergency", "no heating"],
    "hot_water": ["hot water"],
    "pests": ["pests"],
    "noise": ["noise complaints"],
    "pets": ["pets"],
}
TEAMS = ["Guest Communication", "Property Management", "Guest Experience", "Central Ops", "FinOps",
         "cleaning partner", "technician", "building management", "owner"]


# ---------------------------------------------------------------- extraction
def _sections(text: str) -> list[dict]:
    out, cur = [], None
    for i, line in enumerate(text.splitlines(), 1):
        if line.startswith("## "):
            cur = {"section": line[3:].strip(), "line": i, "body": []}
            out.append(cur)
        elif cur is not None:
            cur["body"].append(line)
    for s in out:
        s["text"] = "\n".join(s["body"]).strip()
    return out


def _status_for(section_text: str) -> tuple[str, str | None]:
    for pattern, status in CONTESTED_MARKS:
        m = re.search(pattern, section_text)
        if m:
            return status, (m.group(1).strip() if m.groups() else m.group(0).strip())
    return "settled", None


def _case_types(section: str, body: str) -> list[str]:
    hay = (section + " " + body).lower()
    return sorted({k for k, words in CASE_WORDS.items() if any(w in hay for w in words)})


def _teams(body: str) -> list[str]:
    m = re.search(r"\*\*Teams:\*\*\s*([^\n]+)", body)
    found = [t for t in TEAMS if t.lower() in (m.group(1).lower() if m else body.lower())]
    return found


def _quote_ok(quote: str, source_text: str) -> bool:
    """The anti-hallucination gate: the quote must appear in the source, verbatim up to whitespace."""
    norm = lambda s: re.sub(r"\s+", " ", s).strip().lower()
    return len(quote.strip()) >= 20 and norm(quote) in norm(source_text)


def extract(force: bool = False) -> dict:
    """Build the ledger from HOW_WE_WORK.md + the knowledge entries. Cached; Gemini optional."""
    if CACHE.exists() and not force:
        return json.loads(CACHE.read_text())
    from . import llm
    rules: list[dict] = []
    text = HOW.read_text() if HOW.exists() else ""
    n = 0
    for sec in _sections(text):
        if sec["section"].startswith(("Not covered", "Rules that hold")) or not sec["text"]:
            continue
        status, note = _status_for(sec["text"])
        steps = [s for s in re.findall(r"^\d+\.\s+(.+)$", sec["text"], re.M)]
        llm_rules = _llm_rules(llm, sec) if llm.enabled() else []
        pairs = llm_rules or [{"if": sec["section"], "then": s, "quote": s} for s in steps]
        for r in pairs:
            quote = (r.get("quote") or "").strip()
            if not _quote_ok(quote, sec["text"]):
                continue  # rejected: not verbatim in the source
            n += 1
            rules.append({
                "id": f"R-{n:03d}",
                "if": (r.get("if") or sec["section"])[:200],
                "then": (r.get("then") or "")[:300],
                "because": (r.get("because") or "")[:300],
                "source": {"doc": "HOW_WE_WORK.md", "section": sec["section"], "quote": quote[:400],
                           "line": sec["line"], "author": "Arbio operations"},
                "status": status, "note": note,
                "case_types": _case_types(sec["section"], sec["text"]), "teams": _teams(sec["text"]),
                "decider": _decider(sec["text"], status),
                "governs": _governs(note, status)[0], "scope": _governs(note, status)[1],
            })
    rules += _general_rules(text, n)
    rules += _knowledge_rules(len(rules))
    rules += _gap_rules(text, len(rules))
    out = {"built_at": datetime.now().isoformat(timespec="seconds"), "rules": rules,
           "counts": _counts(rules), "sources": ["research/HOW_WE_WORK.md", "data/arbio/knowledge.json"]}
    CACHE.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    return out


def _llm_rules(llm, sec: dict) -> list[dict]:
    """Gemini turns one process section into IF/THEN/BECAUSE rules; quotes are checked by the caller."""
    out = llm._json(llm._ask(
        "Turn one operations process into rules. JSON only: "
        '{"rules":[{"if":"the situation","then":"what to do","because":"why, from the text",'
        '"quote":"a VERBATIM sentence copied exactly from the text that states this rule"}]}. '
        "Copy the quote character for character from the text; never paraphrase it. Max 4 rules.",
        f"Process: {sec['section']}\n\n{sec['text'][:3000]}", 1200))
    return (out or {}).get("rules", []) if isinstance(out, dict) else []


def _general_rules(text: str, start: int) -> list[dict]:
    """The 'Rules that hold for most cases' block: the strongest rules in the document."""
    sec = next((s for s in _sections(text) if s["section"].startswith("Rules that hold")), None)
    if not sec:
        return []
    out = []
    for i, line in enumerate(re.findall(r"^- \*\*(.+?)\*\*\s*(.+)$", sec["text"], re.M), start + 1):
        title, body = line
        out.append({"id": f"R-{i:03d}", "if": f"any case ({title.rstrip('.')})", "then": body.strip()[:300],
                    "because": "Arbio's general rule, applies to most cases",
                    "source": {"doc": "HOW_WE_WORK.md", "section": "Rules that hold for most cases",
                               "quote": f"**{title}** {body}".strip()[:400], "line": sec["line"],
                               "author": "Arbio operations"},
                    "status": "settled", "note": None, "case_types": [], "teams": _teams(body),
                    "decider": None, "governs": [], "scope": "guest"})
    return out


def _knowledge_rules(start: int) -> list[dict]:
    """Knowledge entries become rules; old ones are flagged stale against a known change in the data."""
    p = ROOT / "data" / "arbio" / "knowledge.json"
    if not p.exists():
        return []
    out = []
    for i, k in enumerate(json.loads(p.read_text()), start + 1):
        rev = k["latestRevision"]
        if not k.get("aiEligible") or k["status"] != "published":
            continue
        body = re.sub(r"\s+", " ", rev["bodyMarkdown"]).strip()
        age_days = (datetime(2026, 11, 28) - datetime.fromisoformat(rev["createdAt"][:10])).days
        out.append({"id": f"R-{i:03d}", "if": f"a question about {rev['title']}", "then": body[:300],
                    "because": "written by the team for this apartment/building",
                    "source": {"doc": "knowledge.json", "section": rev["title"], "quote": body[:400],
                               "line": None, "author": rev.get("createdBy") or "Arbio team",
                               "written": rev["createdAt"][:10]},
                    "status": "stale" if age_days > 365 else "settled",
                    "note": f"written {rev['createdAt'][:10]}, {age_days} days old" if age_days > 365 else None,
                    "case_types": _case_types(rev["title"], body), "teams": [],
                    "decider": "Property Management", "links": [l["resourceId"] for l in k["links"]],
                    "governs": ["apply_policy"] if age_days > 365 else [], "scope": "internal"})
    return out


def _gap_rules(text: str, start: int) -> list[dict]:
    """Arbio states plainly what has no written process at all."""
    sec = next((s for s in _sections(text) if s["section"].startswith("Not covered")), None)
    if not sec:
        return []
    topics = {"pests": "pests", "noise": "noise complaints", "pets": "pets",
              "other": "disputes with booking platforms"}
    quote = sec["text"].strip()
    return [{"id": f"R-{start + i + 1:03d}", "if": f"a case about {label}", "then": "",
             "because": "Arbio states there is no written process for this",
             "source": {"doc": "HOW_WE_WORK.md", "section": "Not covered here", "quote": quote[:400],
                        "line": sec["line"], "author": "Arbio operations"},
             "status": "gap", "note": "no written process; ask the mentors how it goes in practice",
             "case_types": [ct], "teams": [], "decider": "Guest Experience",
             "governs": ["apply_policy", "commit_money", "commit_time"], "scope": "guest"}
            for i, (ct, label) in enumerate(topics.items())]


GOVERNS = [
    (r"free or paid|paid|compensation|refund|money|limits are not set", ["commit_money", "apply_policy"], "guest"),
    (r"\bmove\b|relocat|stays blocked|before Guest Experience agrees", ["relocate", "apply_policy"], "guest"),
    (r"not fully written down|no written process", ["apply_policy", "commit_time"], "guest"),
    (r"who assigns|which team|who usually|ownership", ["dispatch"], "internal"),
    (r"guide .*is old|is older than", ["apply_policy"], "internal"),
]


def _governs(note: str | None, status: str) -> tuple[list[str], str]:
    """Which capabilities an unsettled rule gates, and whether the guest is affected.
    An internal ambiguity (who assigns the job) must not block the guest conversation."""
    text = (note or "") if status != "gap" else (note or "no written process")
    for pattern, caps, scope in GOVERNS:
        if re.search(pattern, text, re.I):
            return caps, scope
    return (["apply_policy", "commit_money"], "guest") if status == "gap" else (["dispatch"], "internal")


def _decider(body: str, status: str) -> str | None:
    if status == "settled":
        return None
    for t in ("Guest Experience", "Property Management", "Central Ops", "Guest Communication"):
        if t.lower() in body.lower():
            return t
    return "Property Management"


def _counts(rules: list[dict]) -> dict:
    c = {"total": len(rules)}
    for s in ("settled", "contested", "stale", "gap"):
        c[s] = sum(r["status"] == s for r in rules)
    return c


# ---------------------------------------------------------------- runtime
_debt: dict[str, list[str]] = {}       # rule id -> case ids it blocked
_amendments: dict[str, list[dict]] = {}


def load_amendments() -> None:
    global _amendments
    if AMEND.exists():
        _amendments = json.loads(AMEND.read_text())


def question_key(rule: dict) -> str:
    """A contradiction, not a line. Rules from the same section carrying the same unsettled note are one
    question: answering it once settles all of them."""
    return f"{rule['source']['section']}::{rule.get('note') or rule['status']}"


def answered_questions() -> set[str]:
    load_amendments()
    keys = set()
    for r in extract()["rules"]:
        if _amendments.get(r["id"]):
            keys.add(question_key(r))
    return keys


def rules_for(case_type: str, status: tuple[str, ...] = ("settled", "contested", "stale", "gap")) -> list[dict]:
    return [r for r in extract()["rules"] if r["status"] in status and case_type in (r.get("case_types") or [])]


def open_question(case_type: str, capability: str | None = None, scope: str | None = None) -> dict | None:
    """The first unsettled rule for this case type with no amendment yet, narrowed to what it governs.
    `capability`: only rules that gate that capability. `scope`: "guest" (affects what the guest is told
    or given) or "internal" (affects who does the work). An internal ambiguity never blocks the guest."""
    load_amendments()
    answered = answered_questions()
    for r in rules_for(case_type, ("contested", "gap", "stale")):
        if _amendments.get(r["id"]) or question_key(r) in answered:
            continue
        if r["status"] == "stale" and capability is None:
            continue  # stale alone never blocks; it only gates the capability it governs
        if scope and r.get("scope") != scope:
            continue
        if capability and capability not in (r.get("governs") or []):
            continue
        return r
    return None


def blocked(case_id: str, rule_id: str) -> None:
    _debt.setdefault(rule_id, [])
    if case_id not in _debt[rule_id]:
        _debt[rule_id].append(case_id)


def amend(rule_id: str, answer: str, by: str, case_id: str | None = None) -> dict:
    """A decider answers an open question: it becomes a rule with provenance, and the debt clears."""
    load_amendments()
    rule = next((r for r in extract()["rules"] if r["id"] == rule_id), None)
    if not rule:
        return {"ok": False, "error": "unknown rule"}
    entry = {"at": datetime.now().isoformat(timespec="seconds"), "by": by, "answer": answer[:500],
             "case_id": case_id, "blocked_cases": list(_debt.get(rule_id, []))}
    _amendments.setdefault(rule_id, []).append(entry)
    AMEND.write_text(json.dumps(_amendments, indent=1, ensure_ascii=False))
    _debt.pop(rule_id, None)
    return {"ok": True, "rule": rule_id, "amendment": entry}


def view() -> dict:
    """The ledger as the dashboard shows it: rules, status, provenance, debt, amendments."""
    load_amendments()
    data = extract()
    by_question: dict[str, list] = {}
    for r in data["rules"]:
        if _amendments.get(r["id"]):
            by_question.setdefault(question_key(r), []).extend(_amendments[r["id"]])
    rules = []
    for r in data["rules"]:
        own = _amendments.get(r["id"], [])
        shared = [] if own else by_question.get(question_key(r), [])
        rules.append({**r, "debt": len(_debt.get(r["id"], [])), "blocked_cases": _debt.get(r["id"], []),
                      "amendments": own or shared, "answered_via": None if own else (r["id"] if not shared else "same question")})
    counts = dict(data["counts"])
    counts["amended"] = len({question_key(r) for r in rules if r["amendments"]})
    counts["debt_cases"] = sum(r["debt"] for r in rules)
    return {"built_at": data["built_at"], "sources": data["sources"], "counts": counts, "rules": rules}
