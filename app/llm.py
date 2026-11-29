"""Model layer: Google Gemini (partner tech) for every AI decision, plus Tavily web search.

Everything here degrades gracefully: no key or an API error returns None and the caller falls back,
so the demo never goes silent.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

_client = None
CACHING = os.environ.get("FIXFLOW_CONTEXT_CACHE", "1") != "0"


# Two tiers. FAST answers the guest (chat, phone, vision, copilot, helpers): low latency matters most.
# SMART does the Dispatcher's routing / ticket decisions: quality matters most. Each tier falls back down its
# chain; quota (429) rejections come back in ~0.1 s so trying better models first costs nothing.
TIERS = {
    "fast": ["gemini-4-hydrogen", "gemini-4-neon", "gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"],
    "smart": ["gemini-4-argon", "gemini-4-carbon", "gemini-4-neon", "gemini-4-hydrogen", "gemini-3.8-flash"],
}
FALLBACKS = TIERS["smart"]
_sticky: dict[str, tuple[str, float]] = {}  # tier -> (model that answered, reuse until)
_last: str | None = None


def model(tier: str = "smart") -> str:
    env = os.environ.get("FIXFLOW_MODEL_" + tier.upper()) or (os.environ.get("FIXFLOW_MODEL") if tier == "smart" else None)
    return env or TIERS[tier][0]


def _chain(tier: str = "smart") -> list[str]:
    import time
    seen, out = set(), []
    st = _sticky.get(tier)
    first = [st[0]] if st and time.time() < st[1] else []
    for m in [*first, model(tier), *TIERS[tier]]:
        if m and m not in seen:
            seen.add(m)
            out.append(m)
    return out


def active_model() -> str | None:
    return _last


OVERRIDE: dict[str, str] = {}  # runtime model switch per tier (set from /api/models)


def generate(contents, config, tier: str = "smart"):
    """generate_content across the tier's model chain: a busy or slow model never blocks the demo.
    `config` may be a callable(model) -> (contents, config) so each model can use its own context cache."""
    import time
    global _last
    last = None
    chain = _chain(tier)
    if OVERRIDE.get(tier):
        chain = [OVERRIDE[tier]] + [m for m in chain if m != OVERRIDE[tier]]
    for m in chain:
        try:
            c, cfg = config(m) if callable(config) else (contents, config)
            resp = _get().models.generate_content(model=m, contents=c, config=cfg)
            _sticky[tier] = (m, time.time() + 90)
            _last = m
            return resp
        except Exception as ex:  # noqa: BLE001
            last = ex
            code = getattr(ex, "code", None) or getattr(ex, "status_code", None)
            if code not in (408, 429, 500, 503, 504, None) and "DEADLINE" not in str(ex):
                raise
    raise last


def enabled() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))


def _get():
    global _client
    if _client is None:
        from google import genai
        from google.genai import types
        _client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"),
                               http_options=types.HttpOptions(timeout=45000, retry_options=types.HttpRetryOptions(attempts=1)))
    return _client


# ---------------------------------------------------------------- tool-calling chat
# ---------------------------------------------------------------- Gemini context caching
_caches: dict[tuple[str, str], tuple[str | None, float]] = {}  # (model, static hash) -> (cache name or None, expires)
CACHE_TTL = 3600
cache_stats = {"hits": 0, "created": 0, "unavailable": 0, "mode": "explicit"}


def cached_prefix(model_name: str, static_system: str, tools: list[dict]) -> str | None:
    """Return a Gemini cache name holding the static system prompt + tool declarations, or None if caching
    isn't possible for this model (too small, unsupported, error). Never raises."""
    import hashlib
    import time
    key = (model_name, hashlib.sha256((static_system + repr([t["name"] for t in tools])).encode()).hexdigest()[:16])
    hit = _caches.get(key)
    if hit and time.time() < hit[1]:
        if hit[0]:
            cache_stats["hits"] += 1
        return hit[0]
    try:
        from google.genai import types
        decls = [types.FunctionDeclaration(name=t["name"], description=t["description"],
                                           parameters_json_schema=t["input_schema"]) for t in tools]
        c = _get().caches.create(model=model_name, config=types.CreateCachedContentConfig(
            display_name="fixflow-" + key[1], system_instruction=static_system,
            tools=[types.Tool(function_declarations=decls)], ttl=f"{CACHE_TTL}s"))
        _caches[key] = (c.name, time.time() + CACHE_TTL - 120)
        cache_stats["created"] += 1
        return c.name
    except Exception as ex:  # noqa: BLE001  e.g. below the minimum token count or model without caching
        global CACHING
        _caches[key] = (None, time.time() + 600)
        cache_stats["unavailable"] += 1
        if "404" in str(ex) or "Not Found" in str(ex):
            CACHING = False  # caching API not enabled for this project: stop trying, rely on implicit prefix caching
            cache_stats["mode"] = "implicit (explicit API not available on this project)"
        return None


@dataclass
class Call:
    id: str
    name: str
    args: dict


@dataclass
class Turn:
    text: str
    calls: list[Call]
    raw: object = None  # provider content to append back to the history


@dataclass
class ToolChat:
    """A provider-neutral tool-calling conversation. Agents only use this interface."""
    system: str
    tools: list[dict]           # [{"name","description","input_schema"}]
    history: list = field(default_factory=list)
    tier: str = "smart"
    context: str = ""          # dynamic part (live context); `system` is the static, cacheable part

    def add_user(self, text: str, image_jpeg: bytes | None = None) -> None:
        from google.genai import types
        parts = [types.Part.from_text(text=text)]
        if image_jpeg:
            parts.append(types.Part.from_bytes(data=image_jpeg, mime_type="image/jpeg"))
        self.history.append(types.Content(role="user", parts=parts))

    def add_model_text(self, text: str) -> None:
        from google.genai import types
        self.history.append(types.Content(role="model", parts=[types.Part.from_text(text=text)]))

    def step(self) -> Turn:
        from google.genai import types
        decls = [types.FunctionDeclaration(name=t["name"], description=t["description"],
                                           parameters_json_schema=t["input_schema"]) for t in self.tools]
        ctx_msg = [types.Content(role="user", parts=[types.Part.from_text(text="LIVE CONTEXT (now):\n" + self.context)])] if self.context else []
        auto = types.AutomaticFunctionCallingConfig(disable=True)

        def build(model_name):
            name = cached_prefix(model_name, self.system, self.tools) if CACHING else None
            if name:  # static prompt + tools come from the cache; only live context + conversation are sent
                return ctx_msg + self.history, types.GenerateContentConfig(cached_content=name, temperature=0.3,
                                                                          automatic_function_calling=auto)
            # identical static prefix every call (system + tools) -> Gemini's implicit prefix caching can apply
            return ctx_msg + self.history, types.GenerateContentConfig(
                system_instruction=self.system, temperature=0.3,
                tools=[types.Tool(function_declarations=decls)], automatic_function_calling=auto)
        resp = generate(None, build, tier=self.tier)
        content = resp.candidates[0].content
        self.history.append(content)
        calls, text = [], []
        for i, p in enumerate(content.parts or []):
            if getattr(p, "function_call", None):
                fc = p.function_call
                calls.append(Call(id=fc.id or f"call{i}", name=fc.name, args=dict(fc.args or {})))
            elif getattr(p, "text", None):
                text.append(p.text)
        return Turn(text="".join(text), calls=calls, raw=content)

    def add_results(self, results: list[tuple[Call, dict]]) -> None:
        from google.genai import types
        self.history.append(types.Content(role="user", parts=[
            types.Part.from_function_response(name=c.name, response={"result": r}) for c, r in results]))


# ---------------------------------------------------------------- one-shot helpers
def _ask(system: str, user: str, max_tokens: int = 300, image_jpeg: bytes | None = None) -> str | None:
    if not enabled():
        return None
    try:
        from google.genai import types
        parts = [types.Part.from_text(text=user)]
        if image_jpeg:
            parts.append(types.Part.from_bytes(data=image_jpeg, mime_type="image/jpeg"))
        resp = generate([types.Content(role="user", parts=parts)],
                        types.GenerateContentConfig(system_instruction=system, max_output_tokens=max_tokens + 512, temperature=0.3),  # Gemini 4 thinks first: leave room
                        tier="fast")
        return (resp.text or "").strip() or None
    except Exception:  # noqa: BLE001  network, quota, bad key: fall back
        return None


def _json(out: str | None) -> dict | None:
    if not out:
        return None
    try:
        return json.loads(out[out.find("{"): out.rfind("}") + 1])
    except ValueError:
        return None


def classify(text: str, case_types: dict[str, str]) -> str | None:
    options = "\n".join(f"- {k}: {v}" for k, v in case_types.items())
    v = _json(_ask('You route guest messages for a short-stay apartment operator. JSON only: {"case": "<key or none>"}.',
                   f"Case types:\n{options}\n\nGuest message: {text!r}", 60))
    key = v.get("case") if v else None
    return key if key in case_types else None


def reply_intent(text: str) -> str | None:
    v = _json(_ask('A guest was asked to try a fix. JSON only: {"intent": "fixed" | "not_fixed" | "other"}.', text, 40))
    key = v.get("intent") if v else None
    return key if key in {"fixed", "not_fixed", "other"} else None


def polish(draft: str, guest_name: str, language: str) -> str:
    out = _ask("Rewrite this message from an apartment host to a guest. Keep every fact, code, time and promise "
               "exactly. Warm, short, no more than the draft says. Keep **bold** markers. "
               f"Write in language code '{language}'. Output only the message.",
               f"Guest first name: {guest_name}\nDraft: {draft}")
    return out or draft


def vision(prompt: str, image_jpeg: bytes) -> str | None:
    """Read one frame. The budget is generous because a cramped one came back empty: the model
    spends tokens thinking before it writes, and a 200-token ceiling left nothing to write with."""
    return _ask("You inspect photos and camera frames for an apartment operations team. "
                "Be brief, literal and specific. Never guess.", prompt, 600, image_jpeg)


def copilot(context_json: str) -> dict | None:
    v = _json(_ask(
        "You are a copilot for a guest-communication agent at a short-stay apartment operator. From the live case "
        'context return JSON only: {"summary": one sentence, "next_step": the single most useful action for the human '
        'now, "suggested_reply": a message they can send the guest as-is (guest language, concrete times, no internal '
        'IDs), "flags": [short risk warnings]}.', context_json, 500))
    if not v or not all(k in v for k in ("summary", "next_step", "suggested_reply")):
        return None
    v["flags"] = [str(f) for f in v.get("flags", [])][:4]
    return v


# ---------------------------------------------------------------- Tavily
def search_enabled() -> bool:
    return bool(os.environ.get("TAVILY_API_KEY"))


def web_search(query: str, max_results: int = 5) -> dict:
    """Tavily search, trimmed to what an agent needs to compare fixes."""
    if not search_enabled():
        return {"error": "web search unavailable (no TAVILY_API_KEY); use the playbook"}
    try:
        from tavily import TavilyClient
        r = TavilyClient(api_key=os.environ["TAVILY_API_KEY"]).search(
            query=query, max_results=max_results, include_answer=True, search_depth="basic")
    except Exception as ex:  # noqa: BLE001
        return {"error": f"search failed: {str(ex)[:120]}"}
    return {"answer": r.get("answer"),
            "results": [{"title": x.get("title"), "url": x.get("url"), "snippet": (x.get("content") or "")[:400]}
                        for x in r.get("results", [])[:max_results]]}
