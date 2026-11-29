"""Phone line (Vonage Voice API): the AI calls the guest back on a real phone.

Flow: Concierge asks for the guest's number -> call_guest tool -> Vonage outbound call with an inline NCCO
-> guest hears the Concierge (Gradium voice, streamed from /api/phone/audio) -> Vonage speech recognition
-> POST /api/phone/input -> same engine/agents as chat -> next NCCO with the reply. Only /api/phone/* is public
(Tailscale Funnel); everything else stays tailnet-only.
"""
from __future__ import annotations

import asyncio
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
_phrase_cache: dict[tuple[str, str], str] = {}  # (lang, text) -> audio id, kept across calls (instant playback)


def _silence_wav(seconds: float = 4.0, rate: int = 16000) -> bytes:
    import struct
    n = int(seconds * rate)
    return (b"RIFF" + struct.pack("<I", 36 + n * 2) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
            + b"data" + struct.pack("<I", n * 2) + b"\x00\x00" * n)


audio_hold = _silence_wav()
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


async def say(text: str, lang: str, cache: bool = False) -> list[dict]:
    """NCCO actions that speak `text`: Gradium audio when available, Vonage TTS otherwise.
    cache=True keeps the audio for reuse (fixed phrases play instantly)."""
    from . import voice
    clean = text.replace("**", "")
    if cache and (lang, clean) in _phrase_cache:
        return [{"action": "stream", "streamUrl": [f"{PUBLIC}/api/phone/audio/{_phrase_cache[(lang, clean)]}.wav"]}]
    wav = await voice.tts(clean, lang) if voice.enabled() else None
    if wav:
        aid = secrets.token_urlsafe(10)
        audio[aid] = wav
        if cache:
            _phrase_cache[(lang, clean)] = aid
        return [{"action": "stream", "streamUrl": [f"{PUBLIC}/api/phone/audio/{aid}.wav"]}]
    return [{"action": "talk", "text": clean[:1500], "language": LANG.get(lang, "en-GB")}]


async def start_confirmed(rid: str, to: str, greeting: str, lang: str, tries: int = 6) -> dict:
    """Start a call and only report success once the handset is really ringing.

    Vonage answers 201 "started" the moment it accepts the request, long before it knows whether
    the number is reachable. An unreachable handset comes back "failed" with zero duration a second
    later. Telling a guest "calling you now" for a call that never rang is worse than saying it
    could not be placed, so the claim waits for the evidence.
    """
    out = await start(rid, to, greeting, lang)
    uuid = out.get("call")
    if not out.get("ok") or not uuid:
        return out
    for _ in range(tries):
        await asyncio.sleep(1.2)
        status = await call_status(uuid)
        if status in ("ringing", "answered", "completed"):
            return {**out, "status": status}
        if status in ("failed", "rejected", "unanswered", "busy", "timeout"):
            from .obs import log
            log("phone", "call_dropped", rid=rid, status=status)
            calls.pop(uuid, None)
            from . import logistics
            logistics.live_guest_calls.pop(rid, None)
            return {"ok": False, "status": status, "call": uuid,
                    "error": f"the network did not connect the call ({status}); "
                             f"the phone may be off or out of coverage"}
    return {**out, "status": "started", "unconfirmed": True}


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
    from . import logistics
    if d.get("uuid"):
        logistics.live_guest_calls[rid] = d["uuid"]
    return {"ok": True, "call": d.get("uuid"), "status": d.get("status"), "to": "+" + number[:3] + "…" + number[-2:]}


FILLER = {"en": "One moment, let me check that for you.", "de": "Einen Moment, ich schaue kurz nach.",
          "it": "Un momento, controllo subito.", "fr": "Un instant, je vérifie.", "es": "Un momento, lo compruebo."}


async def warm(langs=("en", "de")) -> None:
    """Pre-generate fixed phrases with Gradium so calls never wait for them."""
    for lang in langs:
        for t in (FILLER.get(lang, FILLER["en"]), "Hi, this is Arbio guest support. How can I help you today?",
                  "Sorry, I didn't catch that. Could you say it again?"):
            await say(t, lang, cache=True)


async def hold_ncco(lang: str) -> list[dict]:
    """Returned to Vonage within ~100 ms: a filler sentence, then quiet hold until we transfer the answer in."""
    return [*(await say(FILLER.get(lang, FILLER["en"]), lang, cache=True)),
            {"action": "stream", "streamUrl": [f"{PUBLIC}/api/phone/audio/hold.wav"], "loop": 0}]


def transfer(uuid: str, ncco: list[dict]) -> int:
    """Replace what the live call is doing with a new NCCO (the AI's answer + listen again)."""
    r = httpx.put(f"https://api.nexmo.com/v1/calls/{uuid}", timeout=15, headers={"Authorization": "Bearer " + _jwt()},
                  json={"action": "transfer", "destination": {"type": "ncco", "ncco": ncco}})
    return r.status_code


async def call_status(uuid: str) -> str | None:
    """What Vonage made of a call we started. A trial account accepts a call to an unverified number
    and fails it a second later, so 'started' is not the same as 'ringing'."""
    import httpx
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get(f"https://api.nexmo.com/v1/calls/{uuid}",
                                 headers={"Authorization": f"Bearer {_jwt()}"})
        return r.json().get("status") if r.status_code == 200 else None
    except Exception:  # noqa: BLE001
        return None
