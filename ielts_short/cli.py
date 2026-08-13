from __future__ import annotations

import argparse
import json
from pathlib import Path

from .pipeline import run


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Compile XHS notes into IELTS writing short videos")
    p.add_argument("--input", default="./data/xhs", type=Path, help="A JSONL file or directory")
    p.add_argument("--language", default="en", help="MVP supports en")
    p.add_argument("--output", default="./outputs", type=Path)
    p.add_argument("--mode", choices=["auto","openai","demo"], default="auto")
    p.add_argument("--model", default="gpt-5-mini")
    p.add_argument("--voice-id", default=None, help="ElevenLabs voice ID (or ELEVENLABS_VOICE_ID)")
    p.add_argument("--tts-model", default="eleven_flash_v2_5")
    p.add_argument("--speech-speed", type=float, default=1.0, help="ElevenLabs speed, 0.7-1.2")
    p.add_argument("--lesson-offset", type=int, default=0, help="Start at a different deterministic lesson tip")
    p.add_argument("--limit", type=int)
    p.add_argument("--videos", type=int, help="Stop after this many successful videos")
    p.add_argument("--no-image-cache", action="store_true")
    return p


def main() -> None:
    args = parser().parse_args()
    summary = run(args.input, args.output, args.language, args.mode, args.limit, not args.no_image_cache,
                  args.model, args.voice_id, args.tts_model, args.videos, args.speech_speed,
                  args.lesson_offset)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if summary["failed"]:
        raise SystemExit(1)
