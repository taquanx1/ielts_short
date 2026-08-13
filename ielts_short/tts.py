from __future__ import annotations

import os
import time
from pathlib import Path

import httpx


def elevenlabs_speech(text: str, output: Path, voice_id: str, model_id: str = "eleven_flash_v2_5",
                      speed: float = 0.82) -> dict:
    api_key = os.getenv("ELEVENLABS_API_KEY")
    if not api_key:
        raise RuntimeError("ELEVENLABS_API_KEY is required for ElevenLabs narration")
    started = time.perf_counter()
    response = httpx.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
        params={"output_format": "mp3_44100_128"},
        headers={"xi-api-key": api_key, "Content-Type": "application/json"},
        json={
            "text": text,
            "model_id": model_id,
            "voice_settings": {"stability": 0.6, "similarity_boost": 0.75, "style": 0.1,
                               "use_speaker_boost": True, "speed": speed},
        },
        timeout=90,
    )
    if response.status_code == 402:
        try:
            message = response.json().get("detail", {}).get("message", "Payment required")
        except Exception:
            message = "Payment required"
        raise RuntimeError(f"ElevenLabs rejected TTS: {message}")
    response.raise_for_status()
    output.write_bytes(response.content)
    provider_character_cost = int(response.headers.get("character-cost") or len(text))
    rate = 0.05 if "flash" in model_id or "turbo" in model_id else 0.10
    return {
        "provider": "elevenlabs", "model": model_id, "speed": speed, "characters": len(text),
        "provider_character_cost": provider_character_cost,
        "estimated_cost_usd": round(len(text) / 1000 * rate, 6),
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "request_id": response.headers.get("request-id"),
    }
