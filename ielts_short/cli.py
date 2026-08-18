from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import load_config
from .staged_pipeline import run_all
from .stages.idea_generator import generate_ideas
from .stages.optimizer import optimize_and_rank
from .stages.renderer import render_ranked


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Three-stage IELTS short-video pipeline")
    p.add_argument("stage", nargs="?", choices=["ideas", "optimize", "render", "run"], default="run")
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
    p.add_argument("--ideas", type=int, help="Number of source ideas to compile")
    p.add_argument("--variants-per-idea", type=int, help="Structural video.json variants per source idea")
    p.add_argument("--top-n", type=int, help="Number of ranked candidates passed to rendering")
    p.add_argument("--no-image-cache", action="store_true")
    return p


def main() -> None:
    args = parser().parse_args()
    config_path = args.config
    if config_path == Path("config.yaml") and not config_path.exists():
        config_path = Path("config.example.yaml")
    config = load_config(config_path)
    if args.stage == "ideas":
        input_path = args.input or config.idea_generator.input
        output_root = args.output or config.idea_generator.output
    elif args.stage == "optimize":
        input_path = args.input or config.retention_optimizer.input
        output_root = args.output or config.retention_optimizer.output
    elif args.stage == "render":
        input_path = args.input or config.renderer.input
        output_root = args.output or config.renderer.output
    else:
        input_path = args.input or config.idea_generator.input
        output_root = args.output or config.workspace
    mode = args.mode or config.idea_generator.mode
    idea_count = args.ideas or config.idea_generator.ideas
    variants_per_idea = args.variants_per_idea or config.idea_generator.variants_per_idea
    top_n = args.top_n or args.videos or config.retention_optimizer.top_n
    input_offset = args.input_offset if args.input_offset is not None else config.idea_generator.input_offset
    openai_config = config.openai.model_copy(update={"model":args.model or config.openai.model})
    elevenlabs_config = config.elevenlabs.model_copy(update={
        "voice_id":args.voice_id or config.elevenlabs.voice_id,
        "model":args.tts_model or config.elevenlabs.model,
        "speech_speed":args.speech_speed if args.speech_speed is not None else config.elevenlabs.speech_speed,
    })
    config = config.model_copy(update={
        "openai":openai_config, "elevenlabs":elevenlabs_config,
        "idea_generator":config.idea_generator.model_copy(update={
            "limit":args.limit if args.limit is not None else config.idea_generator.limit,
            "lesson_offset":args.lesson_offset if args.lesson_offset is not None else config.idea_generator.lesson_offset,
            "cache_images":False if args.no_image_cache else config.idea_generator.cache_images,
        }),
    })
    if args.stage == "ideas":
        summary = generate_ideas(input_path, output_root, mode, config.openai.model,
                                 config.openai.resolve_api_key(), config.idea_generator.limit, idea_count,
                                 input_offset, config.idea_generator.lesson_offset,
                                 config.idea_generator.cache_images, variants_per_idea,
                                 config.idea_generator.strategies)
    elif args.stage == "optimize":
        summary = optimize_and_rank(input_path, output_root, top_n,
                                    config.retention_optimizer.rounds,
                                    config.retention_optimizer.population_size)
    elif args.stage == "render":
        summary = render_ranked(input_path, output_root, config.elevenlabs.voice_id,
                                config.elevenlabs.model, config.elevenlabs.speech_speed,
                                config.elevenlabs)
    else:
        config = config.model_copy(update={
            "idea_generator":config.idea_generator.model_copy(update={"variants_per_idea":variants_per_idea})
        })
        summary = run_all(config, input_path, output_root, mode, idea_count, top_n, input_offset)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    failed = summary.get("failed", 0) if args.stage != "run" else sum(
        summary[name].get("failed", 0) for name in ("idea_generator", "optimizer", "renderer")
    )
    if failed:
        raise SystemExit(1)
