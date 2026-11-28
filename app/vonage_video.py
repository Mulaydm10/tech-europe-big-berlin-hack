"""Vonage Video sessions for the local guest/ops call demo.

Only session IDs are retained. A fresh publisher token is issued for every join.
The private key is read server-side and never returned to the browser.
"""
from __future__ import annotations

import os
from pathlib import Path
from threading import Lock


class NotConfigured(Exception):
    pass


class NoCall(Exception):
    pass


class VideoCalls:
    def __init__(self) -> None:
        self._lock = Lock()
        self._sessions: dict[str, str] = {}
        self._active: set[str] = set()

    def _client(self):
        application_id = os.environ.get("VONAGE_APPLICATION_ID")
        key_path = os.environ.get("VONAGE_PRIVATE_KEY_PATH")
        if not application_id or not key_path:
            raise NotConfigured
        key = Path(key_path)
        if not key.is_file():
            raise NotConfigured
        import vonage

        return vonage.Vonage(auth=vonage.Auth(application_id=application_id, private_key=key.read_text()))

    def _credentials(self, client, session_id: str) -> dict[str, str]:
        from vonage_video.models import TokenOptions, TokenRole

        token = client.video.generate_client_token(TokenOptions(session_id=session_id, role=TokenRole.PUBLISHER))
        return {
            "applicationId": os.environ["VONAGE_APPLICATION_ID"],
            "sessionId": session_id,
            "token": token.decode() if isinstance(token, bytes) else token,
        }

    def start(self, reservation_id: str) -> dict[str, str]:
        client = self._client()
        with self._lock:
            session_id = self._sessions.get(reservation_id)
            if session_id is None:
                from vonage_video.models import SessionOptions

                session = client.video.create_session(options=SessionOptions())
                session_id = session.session_id
                self._sessions[reservation_id] = session_id
            credentials = self._credentials(client, session_id)
            self._active.add(reservation_id)
            return credentials

    def join(self, reservation_id: str) -> dict[str, str]:
        client = self._client()
        with self._lock:
            if reservation_id not in self._active:
                raise NoCall
            return self._credentials(client, self._sessions[reservation_id])

    def end(self, reservation_id: str) -> None:
        with self._lock:
            self._active.discard(reservation_id)

    def active(self) -> list[str]:
        with self._lock:
            return sorted(self._active)

    def reset(self) -> None:
        with self._lock:
            self._sessions.clear()
            self._active.clear()
