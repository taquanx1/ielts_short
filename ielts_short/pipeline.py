from __future__ import annotations

import json
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .ai import AICompiler, ai_available, demo_compile
from .config import ElevenLabsConfig, RetentionOptimizerConfig
from .models import SourceNote, Storyboard
from .qa import inspect_video
from .render import render_video
from .retention_optimizer import optimize_video, score_candidate
from .source import cache_images, input_files, iter_jsonl, normalize


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = value.model_dump(mode="json") if hasattr(value, "model_dump") else value
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def candidate_document(note, extraction, lesson, storyboard, compiler_mode: str) -> dict:
    """Build the single rankable record before expensive narration/rendering begins."""
    return {
        "version": "1.0",
        "status": "candidate",
        "compiler_mode": compiler_mode,
        "source": note.model_dump(mode="json"),
        "extraction": extraction.model_dump(mode="json"),
        "lesson": lesson.model_dump(mode="json"),
        "storyboard": storyboard.model_dump(mode="json"),
        "ranking": {
            "score": None,
            "rank": None,
            "features": {},
        },
        "render": None,
        "qa": None,
        "usage": None,
    }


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


def remove_question_scenes(storyboard) -> None:
    """Enforce the product rule even if a generated storyboard requests a quiz."""
    storyboard.scenes = [scene for scene in storyboard.scenes if scene.type != "quiz"]
    if len(storyboard.scenes) < 4:
        raise ValueError("Storyboard has fewer than four scenes after removing question scenes")
    missing = max(0.0, 30.0 - sum(scene.duration for scene in storyboard.scenes))
    for scene in storyboard.scenes:
        if missing <= 0:
            break
        addition = min(missing, 15.0 - scene.duration)
        scene.duration += addition
        missing -= addition
    if missing > 0:
        raise ValueError("Storyboard cannot reach 30 seconds without a question scene")
    storyboard.duration_target = sum(scene.duration for scene in storyboard.scenes)


def run(input_path: Path, output_root: Path, language: str, mode: str, limit: Optional[int],
        cache: bool, model: str, voice_id: Optional[str] = None,
        tts_model: str = "eleven_flash_v2_5", target_videos: Optional[int] = None,
        speech_speed: float = 1.0, lesson_offset: int = 0,
        tts_config: Optional[ElevenLabsConfig] = None,
        openai_api_key_env: str = "OPENAI_API_KEY",
        optimizer_config: Optional[RetentionOptimizerConfig] = None,
        input_offset: int = 0) -> dict:
    if language not in {"en", "English"}:
        raise ValueError("MVP output language is English; use --language en")
    use_ai = mode == "openai" or (mode == "auto" and ai_available(openai_api_key_env))
    if mode == "openai" and not ai_available(openai_api_key_env):
        raise RuntimeError(f"--mode openai requires {openai_api_key_env}")
    compiler = AICompiler(model, openai_api_key_env) if use_ai else None
    voice_id = voice_id or os.getenv("ELEVENLABS_VOICE_ID")
    if not voice_id:
        raise RuntimeError("Provide --voice-id or ELEVENLABS_VOICE_ID")
    if not 0.7 <= speech_speed <= 1.2:
        raise ValueError("--speech-speed must be between 0.7 and 1.2")
    summary = {"success": 0, "skipped": 0, "failed": 0, "mode": "openai" if use_ai else "demo", "items": []}
    count = 0
    seen = 0
    produced = 0
    for source_file in input_files(input_path):
        for raw in iter_jsonl(source_file):
            if seen < input_offset:
                seen += 1
                continue
            seen += 1
            if target_videos is not None and produced >= target_videos:
                return summary
            if limit is not None and count >= limit:
                return summary
            count += 1
            note = normalize(raw, source_file)
            item_started = time.perf_counter()
            item_dir = None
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
                remove_question_scenes(storyboard)
                video_record = candidate_document(note, extraction, lesson, storyboard, summary["mode"])
                write_json(item_dir / "video.json", video_record)
                optimizer_config = optimizer_config or RetentionOptimizerConfig()
                if optimizer_config.enabled:
                    optimized_record, optimization_report, optimization_rounds = optimize_video(
                        video_record, optimizer_config.rounds, optimizer_config.population_size,
                    )
                    optimization_dir = item_dir / "optimization"
                    write_json(optimization_dir / "original.json", video_record)
                    for round_info in optimization_rounds:
                        generation_dir = optimization_dir / f"gen_{round_info['generation']:02d}"
                        for candidate_index, candidate in enumerate(round_info["candidates"]):
                            write_json(generation_dir / f"candidate_{candidate_index + 1:02d}.json", candidate)
                        write_json(generation_dir / "scores.json", {
                            "generation": round_info["generation"], "rejected": round_info["rejected"],
                            "scores": round_info["scores"],
                        })
                    write_json(optimization_dir / "final/optimization_report.json", optimization_report)
                    write_json(item_dir / "video.optimized.json", optimized_record)
                    video_record = optimized_record
                    storyboard = Storyboard.model_validate(optimized_record["storyboard"])
                video = item_dir / "final.mp4"
                tts_usage = render_video(storyboard, video, item_dir / "scenes", item_dir / "audio",
                                         voice_id, tts_model, speech_speed, tts_config)
                storyboard.duration_target = sum(s.duration for s in storyboard.scenes)
                qa = inspect_video(video, storyboard)
                status = "success" if qa.status == "pass" else "needs_review"
                manifest = {
                    "source_note_id":note.source_id,"language":"en","topic":extraction.source_topic,
                    "learning_objective":lesson.learning_objective,"duration":storyboard.duration_target,
                    "avatar_used":False,"qa":qa.status,"repair_rounds":0,"status":status,
                    "generated_at":datetime.now(timezone.utc).isoformat(),"compiler_mode":summary["mode"],
                    "usage": {"llm":{"calls":0 if not use_ai else 3,"cost_usd":0.0 if not use_ai else None},
                              "tts":tts_usage,"wall_time_seconds":round(time.perf_counter()-item_started,3)},
                }
                video_record.update({
                    "status": status,
                    "storyboard": storyboard.model_dump(mode="json"),
                    "render": {
                        "video": "final.mp4",
                        "duration_seconds": storyboard.duration_target,
                        "avatar_used": False,
                        "repair_rounds": 0,
                        "generated_at": manifest["generated_at"],
                    },
                    "qa": qa.model_dump(mode="json"),
                    "usage": manifest["usage"],
                })
                if optimizer_config.enabled:
                    actual_score, actual_features, actual_critics, actual_retention = score_candidate(
                        video_record, use_actual_timing=True,
                    )
                    video_record["ranking"]["actual_tts_rescoring"] = {
                        "score": actual_score, "features": actual_features,
                        "critics": actual_critics, "retention_prediction": actual_retention,
                        "selection_effect": "post_render_validation_only",
                    }
                final_record_path = item_dir / ("video.optimized.json" if optimizer_config.enabled else "video.json")
                write_json(final_record_path, video_record)
                summary["success" if status == "success" else "failed"] += 1
                produced += 1
                summary["items"].append({"source_id":note.source_id,"status":status,"output":str(video)})
            except Exception as exc:
                if item_dir is not None and item_dir.exists() and (item_dir / "video.json").exists():
                    video_record["status"] = "failed"
                    video_record["error"] = str(exc)
                    failed_record = item_dir / "video.optimized.json"
                    if not failed_record.exists():
                        failed_record = item_dir / "video.json"
                    write_json(failed_record, video_record)
                summary["failed"] += 1
                summary["items"].append({"source_id":note.source_id,"status":"failed","error":str(exc)})
    return summary
