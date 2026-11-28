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
import time

from fastapi import APIRouter, Header, HTTPException, Query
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


class TokenRequest(BaseModel):
    reservation_id: str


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
        body: WidgetMessage,
        authorization: str | None = Header(default=None),
    ) -> dict:
        _authorize(reservation_id, authorization)
        if reservation_id not in engine.reservations:
            raise HTTPException(404, "reservation not found")
        text = body.text.strip()
        if not text:
            raise HTTPException(400, "message is empty")
        replies = engine.guest_message(reservation_id, text, channel="chat")
        return {**_conversation(engine, reservation_id), "replies": [
            {key: message[key] for key in MESSAGE_FIELDS if key in message}
            for message in replies
        ]}

    return router
