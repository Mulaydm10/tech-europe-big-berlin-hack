"""Gradium (partner tech): the voice of the Concierge on calls. TTS out, STT in.

Both return None when Gradium is not configured or fails; the browser then falls back to its own
speech engine, so a call never goes silent.
"""
from __future__ import annotations

import os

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
        return r.raw_data
    except Exception:  # noqa: BLE001
        return None


async def stt(wav: bytes, lang: str = "en") -> str | None:
    if not enabled() or len(wav) < 2000:
        return None
    lang = lang if lang in SUPPORTED else "any"
    try:
        r = await _get().stt({"input_format": "wav", "json_config": {"language": lang}}, wav)
        return (r.text or "").strip() or None
    except Exception:  # noqa: BLE001
        return None
