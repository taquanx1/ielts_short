from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from ..config import ElevenLabsConfig
from ..costs import empty_llm_usage, tts_totals
from ..models import Storyboard
from ..pipeline import allocate_video_dir, write_json
from ..qa import inspect_video
from ..render import render_hook_variants, render_video
from ..retention_optimizer import score_candidate


def _optimized_paths(root: Path):
    if root.is_file():
        yield root
    else:
        yield from sorted(root.glob("rank_*/video.json"))


def render_ranked(input_root: Path, output_root: Path, voice_id: Optional[str],
                  tts_model: str, speech_speed: float,
                  tts_config: Optional[ElevenLabsConfig] = None) -> dict:
    voice_id = voice_id or os.getenv("ELEVENLABS_VOICE_ID")
    if not voice_id:
        raise RuntimeError("Renderer requires a configured ElevenLabs voice ID")
    summary = {"stage":"renderer", "success":0, "failed":0, "needs_review":0, "items":[]}
    stage_started = time.perf_counter()
    tts_details: list[dict] = []
    by_video: list[dict] = []
    qa_seconds_total = 0.0
    qa_videos = 0
    qa_variants = 0
    for sequence, path in enumerate(_optimized_paths(input_root), 1):
        started = time.perf_counter()
        record = json.loads(path.read_text(encoding="utf-8"))
        source_id = record["source"]["source_id"]
        item_dir = allocate_video_dir(output_root, source_id, sequence)
        try:
            storyboard = Storyboard.model_validate(record["storyboard"])
            hook_variants = record.get("lesson", {}).get("hook_variants") or []
            use_variants = (len(hook_variants) >= 2 and storyboard.scenes[0].type == "hook_payoff"
                            and storyboard.scenes[-1].type == "cta_loop")
            if use_variants:
                tts_usage, variant_infos = render_hook_variants(
                    storyboard, hook_variants, item_dir, voice_id, tts_model, speech_speed, tts_config)
                videos = [item_dir / info["file"] for info in variant_infos]
                manifest = {
                    "lesson_slug": source_id,
                    "generated_at": datetime.now(timezone.utc).isoformat(),
                    "variants": variant_infos,
                }
                write_json(item_dir / "manifest.json", manifest)
            else:
                video = item_dir / "final.mp4"
                tts_usage = render_video(storyboard, video, item_dir / "scenes", item_dir / "audio",
                                         voice_id, tts_model, speech_speed, tts_config)
                variant_infos = [{"id": "single", "file": "final.mp4"}]
                videos = [video]
            storyboard.duration_target = min(30.0, sum(scene.duration for scene in storyboard.scenes))
            render_seconds = time.perf_counter() - started
            qa_started = time.perf_counter()
            qa_reports = [inspect_video(video, storyboard, info.get("duration_s"))
                          for video, info in zip(videos, variant_infos)]
            qa_seconds = time.perf_counter() - qa_started
            qa_seconds_total += qa_seconds
            qa_videos += 1
            qa_variants += len(qa_reports)
            qa = next((report for report in qa_reports if report.status != "pass"), qa_reports[0])
            status = "success" if all(report.status == "pass" for report in qa_reports) else "needs_review"
            record.update({
                "stage":"renderer", "status":status,
                "storyboard":storyboard.model_dump(mode="json"),
                "render":{"videos":[str(v.relative_to(item_dir)) for v in videos],
                          "duration_seconds":storyboard.duration_target,
                          "generated_at":datetime.now(timezone.utc).isoformat(), "avatar_used":False},
                "qa":qa.model_dump(mode="json"),
                "qa_per_variant":{info["id"]: report.model_dump(mode="json")
                                  for info, report in zip(variant_infos, qa_reports)},
                # Carry Stage 1's measured LLM spend through instead of zeroing it.
                "usage":{"llm":(record.get("usage") or {}).get("llm") or empty_llm_usage(
                             note="no Stage 1 LLM usage recorded (demo mode or pre-0.3 artifact)"),
                         "tts":tts_usage,
                         "qa":{"videos_inspected":1, "variants_inspected":len(qa_reports),
                               "cost_usd":0.0, "wall_time_seconds":round(qa_seconds,3),
                               "note":"local ffmpeg + PIL — no paid API"},
                         "render_wall_time_seconds":round(render_seconds,3),
                         "wall_time_seconds":round(time.perf_counter()-started,3)},
            })
            video_llm = record["usage"]["llm"]
            video_tts = tts_totals(tts_usage.get("request_details") or [])
            record["usage"]["total_cost_usd"] = round(
                float(video_llm.get("cost_usd") or 0.0) + video_tts["estimated_cost_usd"], 6)
            tts_details.extend(tts_usage.get("request_details") or [])
            by_video.append({
                "source_id":source_id, "status":status,
                "rank":record.get("ranking", {}).get("rank"),
                "variants":len(variant_infos),
                "llm_cost_usd":round(float(video_llm.get("cost_usd") or 0.0), 6),
                "llm_calls":video_llm.get("calls", 0),
                "tts_cost_usd":video_tts["estimated_cost_usd"],
                "tts_requests":video_tts["requests"],
                "tts_characters":video_tts["characters"],
                "qa_cost_usd":0.0,
                "qa_wall_time_seconds":round(qa_seconds,3),
                "total_cost_usd":record["usage"]["total_cost_usd"],
                "wall_time_seconds":round(time.perf_counter()-started,3),
                "video_json":str(item_dir / "video.json"),
            })
            score, features, critics, retention = score_candidate(record, use_actual_timing=True)
            record["ranking"]["actual_tts_rescoring"] = {
                "score":score,"features":features,"critics":critics,
                "retention_prediction":retention,"selection_effect":"post_render_validation_only",
            }
            write_json(item_dir / "video.json", record)
            summary[status] += 1
            summary["items"].append({"source_id":source_id,"status":status,
                                     "videos":[str(v) for v in videos],
                                     "video_json":str(item_dir / "video.json")})
        except Exception as exc:
            record["stage"] = "renderer"; record["status"] = "failed"; record["error"] = str(exc)
            write_json(item_dir / "video.json", record)
            summary["failed"] += 1
            summary["items"].append({"source_id":source_id,"status":"failed","error":str(exc)})
    summary["usage"] = {
        "tts":tts_totals(tts_details),
        "qa":{"videos_inspected":qa_videos, "variants_inspected":qa_variants, "cost_usd":0.0,
              "wall_time_seconds":round(qa_seconds_total, 3),
              "note":"local ffmpeg + PIL — no paid API"},
        "by_video":by_video,
        "wall_time_seconds":round(time.perf_counter() - stage_started, 3),
    }
    return summary
