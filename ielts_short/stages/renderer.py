from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from ..config import ElevenLabsConfig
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
            qa_reports = [inspect_video(video, storyboard, info.get("duration_s"))
                          for video, info in zip(videos, variant_infos)]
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
                "usage":{"llm":{"calls":0,"cost_usd":0.0}, "tts":tts_usage,
                         "wall_time_seconds":round(time.perf_counter()-started,3)},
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
    return summary
