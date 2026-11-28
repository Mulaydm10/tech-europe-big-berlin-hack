"""Video call by SMS: Vonage texts the guest a one-time link; it opens a video call with the AI concierge in the
phone's browser (no app, no tailnet). Ops can join the same Vonage session from the dashboard.

Only /api/phone/* is public (Tailscale Funnel). The invite page and its endpoints live under /api/phone/v/{token}
and are scoped to one reservation; the token expires after 2 hours.
"""
from __future__ import annotations

import os
import secrets
import time

import httpx

from . import phone

TTL = 2 * 3600
invites: dict[str, dict] = {}  # token -> {rid, phone, created}


def create(rid: str) -> str:
    token = secrets.token_urlsafe(16)
    invites[token] = {"rid": rid, "created": time.time()}
    return token


def resolve(token: str) -> str | None:
    inv = invites.get(token)
    if not inv or time.time() - inv["created"] > TTL:
        return None
    return inv["rid"]


def link(token: str) -> str:
    return f"{phone.PUBLIC}/api/phone/v/{token}"


def send_sms(to: str, text: str) -> dict:
    """Vonage Messages API (application JWT). Needs Messages enabled on the Vonage application."""
    frm = phone.normalize(os.environ.get("VONAGE_FROM_NUMBER", ""))
    number = phone.normalize(to)
    if not (frm and number):
        return {"ok": False, "error": "missing sender (VONAGE_FROM_NUMBER) or recipient number"}
    r = httpx.post("https://api.nexmo.com/v1/messages", timeout=20, headers={"Authorization": "Bearer " + phone._jwt()},
                   json={"message_type": "text", "channel": "sms", "to": number, "from": frm, "text": text})
    ok = r.status_code in (200, 202)
    return {"ok": ok, "status": r.status_code, **({} if ok else {"error": r.text[:300]})}
