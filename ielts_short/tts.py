from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path
from typing import Optional

import httpx

from .config import ElevenLabsConfig


def _offline_speech(text: str, output: Path, speed: float) -> dict:
    """Keyless fallback: silence paced like narration, so offline runs and tests work."""
    words = max(len(text.split()), 1)
    duration = round(words / (2.8 * max(speed, 0.1)) + 0.3, 3)
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
        "-i", "anullsrc=r=44100:cl=mono", "-t", str(duration),
        "-c:a", "libmp3lame", "-b:a", "128k", str(output),
    ], check=True)
    return {
        "provider": "offline_silence", "model": "none", "speed": speed, "characters": len(text),
        "provider_character_cost": 0, "estimated_cost_usd": 0.0,
        "elapsed_seconds": 0.0, "request_id": None,
    }


def elevenlabs_speech(text: str, output: Path, voice_id: str, model_id: str = "eleven_flash_v2_5",
                      speed: float = 1.0, config: Optional[ElevenLabsConfig] = None) -> dict:
    api_key_env = config.api_key_env if config else "ELEVENLABS_API_KEY"
    is_direct_key = api_key_env.startswith("sk_")
    is_env_name = not is_direct_key and bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", api_key_env))
    api_key = os.getenv(api_key_env) if is_env_name else api_key_env
    if os.getenv("IELTS_TTS_OFFLINE") or not api_key:
        return _offline_speech(text, output, speed)
    started = time.perf_counter()
    response = httpx.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
        params={"output_format": config.output_format if config else "mp3_44100_128"},
        headers={"xi-api-key": api_key, "Content-Type": "application/json"},
        json={
            "text": text,
            "model_id": model_id,
            "voice_settings": {
                "stability": config.stability if config else 0.6,
                "similarity_boost": config.similarity_boost if config else 0.75,
                "style": config.style if config else 0.1,
                "use_speaker_boost": config.use_speaker_boost if config else True,
                "speed": speed,
            },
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
    flash_rate = config.flash_cost_per_1000_characters_usd if config else 0.05
    standard_rate = config.standard_cost_per_1000_characters_usd if config else 0.10
    rate = flash_rate if "flash" in model_id or "turbo" in model_id else standard_rate
    return {
        "provider": "elevenlabs", "model": model_id, "speed": speed, "characters": len(text),
        "provider_character_cost": provider_character_cost,
        "estimated_cost_usd": round(len(text) / 1000 * rate, 6),
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "request_id": response.headers.get("request-id"),
    }
