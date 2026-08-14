from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import load_config
from .pipeline import run


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Compile XHS notes into IELTS writing short videos")
    p.add_argument("--config", default="./config.yaml", type=Path)
    p.add_argument("--input", type=Path, help="Override the configured JSONL file or directory")
    p.add_argument("--language", help="Override the configured output language")
    p.add_argument("--output", type=Path, help="Override the configured output directory")
    p.add_argument("--mode", choices=["auto","openai","demo"])
    p.add_argument("--model", help="Override the configured OpenAI model")
    p.add_argument("--voice-id", help="Override the configured ElevenLabs voice ID")
    p.add_argument("--tts-model", help="Override the configured ElevenLabs model")
    p.add_argument("--speech-speed", type=float, help="Override configured speed, 0.7-1.2")
    p.add_argument("--lesson-offset", type=int, help="Override the configured demo lesson offset")
    p.add_argument("--input-offset", type=int, help="Skip this many normalized input records")
    p.add_argument("--limit", type=int)
    p.add_argument("--videos", type=int, help="Stop after this many successful videos")
    p.add_argument("--no-image-cache", action="store_true")
    return p


def main() -> None:
    args = parser().parse_args()
    config_path = args.config
    if config_path == Path("config.yaml") and not config_path.exists():
        config_path = Path("config.example.yaml")
    config = load_config(config_path)
    summary = run(
        args.input or config.input, args.output or config.output, args.language or config.language,
        args.mode or config.mode, args.limit if args.limit is not None else config.limit,
        False if args.no_image_cache else config.cache_images,
        args.model or config.openai.model, args.voice_id or config.elevenlabs.voice_id,
        args.tts_model or config.elevenlabs.model,
        args.videos if args.videos is not None else config.videos,
        args.speech_speed if args.speech_speed is not None else config.elevenlabs.speech_speed,
        args.lesson_offset if args.lesson_offset is not None else config.lesson_offset,
        config.elevenlabs,
        config.openai.api_key_env,
        config.retention_optimizer,
        args.input_offset if args.input_offset is not None else config.input_offset,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if summary["failed"]:
        raise SystemExit(1)
