"""Optional LLM layer. FixFlow must work without it (the rule engine decides); the LLM only
helps understand free text the keywords miss and makes replies sound human."""
from __future__ import annotations

import json
import os

_client = None


def enabled() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def _get():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic()
    return _client


def _ask(system: str, user: str, max_tokens: int = 300) -> str | None:
    if not enabled():
        return None
    try:
        msg = _get().messages.create(
            model=os.environ.get("FIXFLOW_MODEL", "claude-sonnet-5-5"),
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()
    except Exception:  # network, quota, bad key: fall back to rules
        return None


def classify(text: str, case_types: dict[str, str]) -> str | None:
    """Map a guest message to one case-type key, or None."""
    options = "\n".join(f"- {k}: {v}" for k, v in case_types.items())
    out = _ask(
        "You route guest messages for a short-stay apartment operator. Reply with JSON only: "
        '{"case": "<key or none>"}.',
        f"Case types:\n{options}\n\nGuest message: {text!r}",
        60,
    )
    if not out:
        return None
    try:
        key = json.loads(out[out.find("{"): out.rfind("}") + 1]).get("case")
    except (ValueError, AttributeError):
        return None
    return key if key in case_types else None


def reply_intent(text: str) -> str | None:
    """'fixed', 'not_fixed' or 'other' for a guest reply to a troubleshooting step."""
    out = _ask(
        "A guest was asked to try a fix. Classify their reply. JSON only: "
        '{"intent": "fixed" | "not_fixed" | "other"}.',
        text, 40,
    )
    if not out:
        return None
    try:
        v = json.loads(out[out.find("{"): out.rfind("}") + 1]).get("intent")
    except (ValueError, AttributeError):
        return None
    return v if v in {"fixed", "not_fixed", "other"} else None


def polish(draft: str, guest_name: str, language: str) -> str:
    """Make a drafted reply warm and natural, in the guest's language. Facts must not change."""
    out = _ask(
        "Rewrite this message from an apartment host to a guest. Keep every fact, code, time and "
        "promise exactly. Warm, short, no more than the draft says. Keep **bold** markers. "
        f"Write in language code '{language}'. Output only the message.",
        f"Guest first name: {guest_name}\nDraft: {draft}",
    )
    return out or draft


def copilot(context_json: str) -> dict | None:
    """Live assist for the human agent who took over: summary, next move, reply, risk flags."""
    out = _ask(
        "You are a copilot for a guest-communication agent at a short-stay apartment operator. "
        "From the live case context, return JSON only: {\"summary\": one sentence, \"next_step\": "
        "the single most useful action for the human now, \"suggested_reply\": a message they can send "
        "the guest as-is (guest's language, concrete times, no internal IDs), \"flags\": [short risk "
        "warnings, e.g. next guest arriving, guest checking out, repeat issue, safety]}.",
        context_json, 500,
    )
    if not out:
        return None
    try:
        v = json.loads(out[out.find("{"): out.rfind("}") + 1])
    except ValueError:
        return None
    if not all(k in v for k in ("summary", "next_step", "suggested_reply")):
        return None
    v["flags"] = [str(f) for f in v.get("flags", [])][:4]
    return v
