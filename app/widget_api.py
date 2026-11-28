"""Reservation-scoped API for an external guest support widget.

The host's server creates short-lived tokens with ``issue_guest_token``. A browser
uses that token to read one conversation and send messages to the Concierge.
This API intentionally does not expose the operations snapshot.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import os
import secrets
import time

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .engine import Engine

TOKEN_LIFETIME_SECONDS = 24 * 60 * 60
MESSAGE_FIELDS = ("at", "from", "text", "tag", "guide", "by")


def _secret() -> bytes:
    value = os.environ.get("FIXFLOW_WIDGET_SECRET", "")
    if len(value) < 32:
        raise HTTPException(503, "guest widget is not configured")
    return value.encode("utf-8")


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def issue_guest_token(reservation_id: str, *, expires_at: int | None = None) -> str:
    """Call from a trusted server, never from browser code or a public route."""
    payload = {"rid": reservation_id, "exp": expires_at if expires_at is not None else int(time.time()) + TOKEN_LIFETIME_SECONDS}
    encoded = _encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = _encode(hmac.new(_secret(), encoded.encode("ascii"), hashlib.sha256).digest())
    return f"{encoded}.{signature}"


def _authorize(reservation_id: str, authorization: str | None) -> None:
    secret = _secret()
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "invalid guest token")
    try:
        encoded, signature = authorization.removeprefix("Bearer ").split(".", 1)
        expected = hmac.new(secret, encoded.encode("ascii"), hashlib.sha256).digest()
        payload = json.loads(_decode(encoded))
        valid = hmac.compare_digest(_decode(signature), expected)
        valid &= payload.get("rid") == reservation_id
        valid &= type(payload.get("exp")) is int and payload["exp"] > time.time()
    except (ValueError, TypeError, AttributeError, UnicodeError, binascii.Error):
        valid = False
    if not valid:
        raise HTTPException(401, "invalid guest token")


def _conversation(engine: Engine, reservation_id: str) -> dict:
    reservation = engine.reservations[reservation_id]
    unit = engine.units[reservation["unit_id"]]
    return {
        "version": engine.version,
        "reservation": {"id": reservation_id, "unit_name": unit["name"]},
        "messages": [
            {key: message[key] for key in MESSAGE_FIELDS if key in message}
            for message in engine.messages[reservation_id]
        ],
    }


class WidgetMessage(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class WidgetGuestMessage(BaseModel):
    """What the guest sends: words, a picture, or both. A video is sampled to a frame in the browser,
    because the Vision agent reads frames."""
    text: str = Field(default="", max_length=2000)
    image_b64: str | None = Field(default=None)


class TokenRequest(BaseModel):
    reservation_id: str


class DemoSession(BaseModel):
    name: str = Field(default="Guest", max_length=40)
    language: str = Field(default="en", max_length=5)


class CallRequest(BaseModel):
    phone: str = Field(min_length=6, max_length=24)


# ---------------------------------------------------------------- public demo sessions
# The Help button on the public site needs a stay to talk about. Each visitor gets their own, cloned
# from a real Arbio unit, so two people demoing at once never land in the same conversation. Only
# these generated reservations can be opened without the issuer key; every real guest still needs one.
DEMO_PREFIX = "rsv-demo-"
DEMO_MAX = 60                      # keep the engine small; oldest demo stays are recycled
_rate: dict[str, list[float]] = {}  # ip -> recent session starts


def _rate_ok(ip: str, limit: int = 40, window: float = 300.0) -> bool:
    """Generous on purpose: a conference shares one NAT address, so a tight per-IP limit would lock
    out a whole room. It only exists to stop a script opening thousands of stays."""
    now = time.time()
    hits = [t for t in _rate.get(ip, []) if now - t < window]
    _rate[ip] = hits + [now]
    return len(hits) < limit


def _new_demo_stay(engine: Engine, name: str, language: str) -> str:
    from datetime import timedelta
    live = [r for r in engine.reservations if r.startswith(DEMO_PREFIX)]
    while len(live) >= DEMO_MAX:                       # recycle the oldest
        old = live.pop(0)
        engine.reservations.pop(old, None)
        engine.messages.pop(old, None)
        if old in engine.focus:
            engine.focus.remove(old)
    rid = f"{DEMO_PREFIX}{secrets.token_hex(5)}"
    unit = next(iter(engine.units))
    now = engine.now()
    engine.reservations[rid] = {
        "id": rid, "unit_id": unit, "guest_name": name[:40] or "Guest", "guest_phone": None,
        "language": "de" if language == "de" else "en", "guests": 1,
        "check_in": now - timedelta(days=1), "check_out": now + timedelta(days=2),
        "channel": "direct", "notes": "live demo guest from the website", "lifecycle": "during_stay",
        "payment": "paid", "door_code": "2468", "nights": 3,
    }
    engine.messages[rid] = []
    engine.focus.insert(0, rid)
    engine.version += 1
    return rid


def register_widget_routes(engine: Engine) -> APIRouter:
    """Bind the widget routes to the same engine used by the existing guest API."""
    router = APIRouter(prefix="/api/widget", tags=["guest widget"])

    @router.post("/tokens")
    def create_token(body: TokenRequest, x_fixflow_issuer_key: str | None = Header(default=None)) -> dict:
        """Trusted host-server endpoint; never put the issuer key in browser code."""
        issuer_key = os.environ.get("FIXFLOW_WIDGET_ISSUER_KEY")
        if not issuer_key:
            raise HTTPException(503, "guest widget token issuer is not configured")
        if not x_fixflow_issuer_key or not hmac.compare_digest(x_fixflow_issuer_key, issuer_key):
            raise HTTPException(403, "invalid issuer key")
        if body.reservation_id not in engine.reservations:
            raise HTTPException(404, "reservation not found")
        expires_at = int(time.time()) + TOKEN_LIFETIME_SECONDS
        return {
            "reservation_id": body.reservation_id,
            "token": issue_guest_token(body.reservation_id, expires_at=expires_at),
            "expires_at": expires_at,
        }

    @router.post("/demo-session")
    def demo_session(body: DemoSession, request: Request) -> dict:
        """Open a throwaway stay for a visitor on the public site and hand back its guest token.
        Only reservations this route created can be opened this way."""
        ip = (request.client.host if request.client else "?") or "?"
        if not _rate_ok(ip):
            raise HTTPException(429, "too many sessions from this address, try again in a few minutes")
        rid = _new_demo_stay(engine, body.name, body.language)
        expires_at = int(time.time()) + TOKEN_LIFETIME_SECONDS
        unit = engine.units[engine.reservations[rid]["unit_id"]]
        return {"reservation_id": rid, "token": issue_guest_token(rid, expires_at=expires_at),
                "expires_at": expires_at, "unit_name": unit["name"],
                "guest_name": engine.reservations[rid]["guest_name"]}

    @router.post("/{reservation_id}/tts")
    async def widget_tts(reservation_id: str, body: WidgetMessage, authorization: str | None = Header(default=None)):
        """Speak a reply in the Arbio voice (Gradium); the browser voice is the fallback."""
        _authorize(reservation_id, authorization)
        from . import voice
        lang = engine.reservations.get(reservation_id, {}).get("language", "en")
        audio = await voice.tts(body.text[:600], lang)
        if not audio:
            raise HTTPException(503, "voice is not configured")
        return Response(audio, media_type="audio/mpeg")

    @router.post("/{reservation_id}/stt")
    async def widget_stt(reservation_id: str, request: Request, authorization: str | None = Header(default=None)):
        """Transcribe what the guest said (Gradium)."""
        _authorize(reservation_id, authorization)
        from . import voice
        raw = await request.body()
        if not raw:
            raise HTTPException(400, "no audio")
        lang = engine.reservations.get(reservation_id, {}).get("language", "en")
        text = await voice.stt(raw, lang)
        if text is None:
            raise HTTPException(503, "transcription is not configured")
        return {"text": text}

    @router.post("/{reservation_id}/call")
    async def widget_call(reservation_id: str, body: CallRequest, authorization: str | None = Header(default=None)) -> dict:
        """The guest asks to be phoned: the agents call back on the number given."""
        _authorize(reservation_id, authorization)
        from . import phone
        number = phone.normalize(body.phone or "")
        if not number or len(number) < 8:
            raise HTTPException(400, "give a phone number in international format")
        engine.reservations[reservation_id]["guest_phone"] = number
        res = engine.reservations[reservation_id]
        lang = res.get("language", "en")
        greeting = ("Hallo, hier ist Mia von Arbio. Wie kann ich helfen?" if lang == "de"
                    else "Hello, this is Mia from Arbio guest support. How can I help?")
        try:
            out = await phone.start(reservation_id, number, greeting, lang)
        except Exception as exc:                      # Vonage not configured, or the number is unverified
            raise HTTPException(503, f"could not place the call: {exc}") from exc
        return {"ok": True, "calling": number, "detail": out}

    @router.post("/{reservation_id}/video")
    def widget_video(reservation_id: str, authorization: str | None = Header(default=None)) -> dict:
        """A video link for the guest, so the Vision agent can look at the problem."""
        _authorize(reservation_id, authorization)
        from . import video_invite
        try:
            token = video_invite.create(reservation_id)
            return {"ok": True, "token": token, "url": video_invite.link(token)}
        except Exception as exc:
            raise HTTPException(503, f"video is not configured: {exc}") from exc

    @router.get("/{reservation_id}")
    def get_conversation(
        reservation_id: str,
        v: int | None = Query(default=None),
        authorization: str | None = Header(default=None),
    ) -> dict:
        _authorize(reservation_id, authorization)
        if reservation_id not in engine.reservations:
            raise HTTPException(404, "reservation not found")
        if v == engine.version:
            return {"unchanged": True, "version": v}
        return _conversation(engine, reservation_id)

    @router.post("/{reservation_id}/messages")
    def send_message(
        reservation_id: str,
        body: WidgetGuestMessage,
        authorization: str | None = Header(default=None),
    ) -> dict:
        _authorize(reservation_id, authorization)
        if reservation_id not in engine.reservations:
            raise HTTPException(404, "reservation not found")
        text = body.text.strip()
        if not text and not body.image_b64:
            raise HTTPException(400, "message is empty")
        if body.image_b64 and len(body.image_b64) > 3_000_000:
            raise HTTPException(413, "attachment too large")
        replies = engine.guest_message(
            reservation_id, text or "(sent a photo)", body.image_b64,
            channel="video" if body.image_b64 else "chat")
        return {**_conversation(engine, reservation_id), "replies": [
            {key: message[key] for key in MESSAGE_FIELDS if key in message}
            for message in replies
        ]}

    return router
