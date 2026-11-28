"""Gradium (partner tech): the voice of the Concierge on calls. TTS out, STT in.

Both return None when Gradium is not configured or fails; the browser then falls back to its own
speech engine, so a call never goes silent.
"""
from __future__ import annotations

import os

from .obs import log

VOICES = {"en": "4SZHfMpw-p46Ywgs"}  # Harper: modern, confident, friendly
SUPPORTED = {"en", "fr", "de", "es", "pt", "ar", "hi", "ko", "ja", "pl", "sv", "fi", "no", "it", "nl"}
_client = None


def enabled() -> bool:
    return bool(os.environ.get("GRADIUM_API_KEY"))


def _get():
    global _client
    if _client is None:
        import gradium
        _client = gradium.GradiumClient(api_key=os.environ["GRADIUM_API_KEY"])
    return _client


async def tts(text: str, lang: str = "en") -> bytes | None:
    if not enabled() or not text.strip():
        return None
    setup = {"output_format": "wav", "voice_id": os.environ.get("GRADIUM_VOICE_ID") or VOICES.get(lang, VOICES["en"])}
    try:
        r = await _get().tts(setup, text.replace("**", "")[:1200])
        data = r.raw_data
        if not data:
            log("voice", "tts_empty", provider="gradium", voice=setup["voice_id"], chars=len(text))
        return data
    except Exception as exc:  # noqa: BLE001  - never break a reply because the voice failed
        log("voice", "tts_error", provider="gradium", error=f"{type(exc).__name__}: {exc}"[:300])
        return None


async def stt(wav: bytes, lang: str = "en") -> str | None:
    if not enabled() or len(wav) < 2000:
        return None
    lang = lang if lang in SUPPORTED else "any"
    try:
        r = await _get().stt({"input_format": "wav", "json_config": {"language": lang}}, wav)
        heard = (r.text or "").strip()
        if not heard:
            log("voice", "stt_empty", provider="gradium", bytes=len(wav), lang=lang)
        return heard or None
    except Exception as exc:  # noqa: BLE001
        log("voice", "stt_error", provider="gradium", bytes=len(wav),
            error=f"{type(exc).__name__}: {exc}"[:300])
        return None
