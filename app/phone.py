"""Phone line (Vonage Voice API): the AI calls the guest back on a real phone.

Flow: Concierge asks for the guest's number -> call_guest tool -> Vonage outbound call with an inline NCCO
-> guest hears the Concierge (Gradium voice, streamed from /api/phone/audio) -> Vonage speech recognition
-> POST /api/phone/input -> same engine/agents as chat -> next NCCO with the reply. Only /api/phone/* is public
(Tailscale Funnel); everything else stays tailnet-only.
"""
from __future__ import annotations

import os
import re
import secrets
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = os.environ.get("FIXFLOW_PUBLIC_URL", "https://dhruvs-mac-mini.tailaf7ebe.ts.net").rstrip("/")
LANG = {"en": "en-GB", "de": "de-DE", "it": "it-IT", "fr": "fr-FR", "es": "es-ES", "pl": "pl-PL", "nl": "nl-NL"}

calls: dict[str, dict] = {}      # call token -> {rid, uuid, to, started}
audio: dict[str, bytes] = {}     # audio id -> wav (Gradium)
texts: dict[str, str] = {}       # audio id -> text (fallback to Vonage TTS)


def configured() -> bool:
    return bool(os.environ.get("VONAGE_APPLICATION_ID") and _key_path())


def _key_path() -> Path | None:
    p = os.environ.get("VONAGE_PRIVATE_KEY_PATH")
    if not p:
        return None
    k = Path(p).expanduser()
    k = k if k.is_absolute() else ROOT / k
    return k if k.is_file() else None


def _jwt() -> str:
    from vonage_jwt.jwt import JwtClient
    t = JwtClient(os.environ["VONAGE_APPLICATION_ID"], _key_path().read_text()).generate_application_jwt()
    return t.decode() if isinstance(t, bytes) else t


def normalize(number: str) -> str | None:
    n = re.sub(r"[^\d+]", "", number or "")
    if n.startswith("00"):
        n = "+" + n[2:]
    digits = n.lstrip("+")
    return digits if 8 <= len(digits) <= 15 else None


async def say(text: str, lang: str) -> list[dict]:
    """NCCO actions that speak `text`: Gradium audio when available, Vonage TTS otherwise."""
    from . import voice
    clean = text.replace("**", "")
    wav = await voice.tts(clean, lang) if voice.enabled() else None
    if wav:
        aid = secrets.token_urlsafe(10)
        audio[aid] = wav
        return [{"action": "stream", "streamUrl": [f"{PUBLIC}/api/phone/audio/{aid}.wav"]}]
    return [{"action": "talk", "text": clean[:1500], "language": LANG.get(lang, "en-GB")}]


def listen(token: str, lang: str) -> dict:
    return {"action": "input", "type": ["speech"], "eventUrl": [f"{PUBLIC}/api/phone/input/{token}"],
            "speech": {"language": LANG.get(lang, "en-GB"), "endOnSilence": 1.2, "maxDuration": 25, "startTimeout": 8}}


async def start(rid: str, to: str, greeting: str, lang: str) -> dict:
    if not configured():
        return {"ok": False, "error": "phone line not configured (Vonage app id / key)"}
    number = normalize(to)
    if not number:
        return {"ok": False, "error": "that does not look like a phone number; ask for it with country code"}
    token = secrets.token_urlsafe(12)
    ncco = [*(await say(greeting, lang)), listen(token, lang)]
    body = {"to": [{"type": "phone", "number": number}], "ncco": ncco,
            "event_url": [f"{PUBLIC}/api/phone/event/{token}"]}
    frm = os.environ.get("VONAGE_FROM_NUMBER")
    body.update({"from": {"type": "phone", "number": normalize(frm)}} if frm else {"random_from_number": True})
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.post("https://api.nexmo.com/v1/calls", json=body, headers={"Authorization": "Bearer " + _jwt()})
    if r.status_code >= 300:
        return {"ok": False, "error": f"Vonage {r.status_code}: {r.text[:300]}"}
    d = r.json()
    calls[token] = {"rid": rid, "uuid": d.get("uuid"), "to": number, "started": time.time(), "status": d.get("status")}
    return {"ok": True, "call": d.get("uuid"), "status": d.get("status"), "to": "+" + number[:3] + "…" + number[-2:]}
