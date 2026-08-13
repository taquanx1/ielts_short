from __future__ import annotations

import json
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .ai import AICompiler, ai_available, demo_compile
from .models import SourceNote
from .qa import inspect_video
from .render import render_video
from .source import cache_images, input_files, iter_jsonl, normalize


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = value.model_dump(mode="json") if hasattr(value, "model_dump") else value
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def allocate_video_dir(output_root: Path, source_id: str, sequence: int) -> Path:
    """Return a fresh directory; a render never overwrites or shares another video's path."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    base = output_root / f"video_{sequence:03d}_{source_id}_{stamp}"
    candidate = base
    suffix = 1
    while candidate.exists():
        candidate = Path(f"{base}_{suffix}")
        suffix += 1
    return candidate


def run(input_path: Path, output_root: Path, language: str, mode: str, limit: Optional[int],
        cache: bool, model: str, voice_id: Optional[str] = None,
        tts_model: str = "eleven_flash_v2_5", target_videos: Optional[int] = None,
        speech_speed: float = 1.0, lesson_offset: int = 0) -> dict:
    if language not in {"en", "English"}:
        raise ValueError("MVP output language is English; use --language en")
    use_ai = mode == "openai" or (mode == "auto" and ai_available())
    if mode == "openai" and not ai_available():
        raise RuntimeError("--mode openai requires OPENAI_API_KEY")
    compiler = AICompiler(model) if use_ai else None
    voice_id = voice_id or os.getenv("ELEVENLABS_VOICE_ID")
    if not voice_id:
        raise RuntimeError("Provide --voice-id or ELEVENLABS_VOICE_ID")
    if not 0.7 <= speech_speed <= 1.2:
        raise ValueError("--speech-speed must be between 0.7 and 1.2")
    summary = {"success": 0, "skipped": 0, "failed": 0, "mode": "openai" if use_ai else "demo", "items": []}
    count = 0
    produced = 0
    for source_file in input_files(input_path):
        for raw in iter_jsonl(source_file):
            if target_videos is not None and produced >= target_videos:
                return summary
            if limit is not None and count >= limit:
                return summary
            count += 1
            note = normalize(raw, source_file)
            item_started = time.perf_counter()
            try:
                if compiler:
                    item_dir = allocate_video_dir(output_root, note.source_id, produced + 1)
                    if cache:
                        note = cache_images(note, item_dir / "assets/source_images")
                    extraction = compiler.extract(note)
                    if not extraction.suitable:
                        if item_dir.exists():
                            shutil.rmtree(item_dir)
                        summary["skipped"] += 1
                        summary["items"].append({"source_id":note.source_id,"status":"skipped","reason":extraction.suitability_reason})
                        continue
                    lesson = compiler.lesson(extraction)
                    storyboard = compiler.storyboard(lesson)
                else:
                    extraction, lesson, storyboard = demo_compile(note, produced + lesson_offset)
                    if not extraction.suitable:
                        summary["skipped"] += 1
                        summary["items"].append({"source_id":note.source_id,"status":"skipped","reason":extraction.suitability_reason})
                        continue
                    item_dir = allocate_video_dir(output_root, note.source_id, produced + 1)
                    if cache:
                        note = cache_images(note, item_dir / "assets/source_images")
                write_json(item_dir / "source.json", note)
                write_json(item_dir / "extraction.json", extraction)
                write_json(item_dir / "lesson.json", lesson)
                write_json(item_dir / "storyboard.json", storyboard)
                video = item_dir / "final.mp4"
                tts_usage = render_video(storyboard, video, item_dir / "scenes", item_dir / "audio",
                                         voice_id, tts_model, speech_speed)
                storyboard.duration_target = sum(s.duration for s in storyboard.scenes)
                write_json(item_dir / "storyboard.json", storyboard)
                qa = inspect_video(video, storyboard)
                write_json(item_dir / "qa/final.json", qa)
                status = "success" if qa.status == "pass" else "needs_review"
                manifest = {
                    "source_note_id":note.source_id,"language":"en","topic":extraction.source_topic,
                    "learning_objective":lesson.learning_objective,"duration":storyboard.duration_target,
                    "avatar_used":False,"qa":qa.status,"repair_rounds":0,"status":status,
                    "generated_at":datetime.now(timezone.utc).isoformat(),"compiler_mode":summary["mode"],
                    "usage": {"llm":{"calls":0 if not use_ai else 3,"cost_usd":0.0 if not use_ai else None},
                              "tts":tts_usage,"wall_time_seconds":round(time.perf_counter()-item_started,3)},
                }
                write_json(item_dir / "manifest.json", manifest)
                summary["success" if status == "success" else "failed"] += 1
                produced += 1
                summary["items"].append({"source_id":note.source_id,"status":status,"output":str(video)})
            except Exception as exc:
                summary["failed"] += 1
                summary["items"].append({"source_id":note.source_id,"status":"failed","error":str(exc)})
    return summary
