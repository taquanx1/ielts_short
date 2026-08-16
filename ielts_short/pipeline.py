"""Shared artifact contracts used by the three independent pipeline stages.

Execution lives in ``ielts_short.stages`` and ``ielts_short.staged_pipeline``.
This module deliberately contains no end-to-end media workflow.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = value.model_dump(mode="json") if hasattr(value, "model_dump") else value
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def candidate_document(note, extraction, lesson, storyboard, compiler_mode: str) -> dict:
    """Build the stable Stage 1 → Stage 2 candidate contract."""
    return {
        "version": "1.0",
        "stage": "idea_generator",
        "status": "candidate",
        "compiler_mode": compiler_mode,
        "source": note.model_dump(mode="json"),
        "extraction": extraction.model_dump(mode="json"),
        "lesson": lesson.model_dump(mode="json"),
        "storyboard": storyboard.model_dump(mode="json"),
        "ranking": {"score": None, "rank": None, "features": {}},
        "render": None,
        "qa": None,
        "usage": None,
    }


def allocate_video_dir(output_root: Path, source_id: str, sequence: int) -> Path:
    """Return a fresh artifact directory without overwriting an earlier result."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    base = output_root / f"video_{sequence:03d}_{source_id}_{stamp}"
    candidate = base
    suffix = 1
    while candidate.exists():
        candidate = Path(f"{base}_{suffix}")
        suffix += 1
    return candidate


def remove_question_scenes(storyboard) -> None:
    """Enforce the current five-part lesson grammar before optimization."""
    storyboard.scenes = [scene for scene in storyboard.scenes if scene.type != "quiz"]
    if len(storyboard.scenes) < 4:
        raise ValueError("Storyboard has fewer than four scenes after removing question scenes")
    missing = max(0.0, 20.0 - sum(scene.duration for scene in storyboard.scenes))
    for scene in storyboard.scenes:
        if missing <= 0:
            break
        addition = min(missing, 12.0 - scene.duration)
        scene.duration += addition
        missing -= addition
    if missing > 0:
        raise ValueError("Storyboard cannot reach the 20-second planning minimum")
    storyboard.duration_target = sum(scene.duration for scene in storyboard.scenes)
