from __future__ import annotations

import re
from pathlib import Path
from typing import Iterator, Optional

from ..ai import AICompiler, ai_available, create_storyboard_variant, demo_compile
from ..pipeline import allocate_video_dir, candidate_document, remove_question_scenes, write_json
from ..source import cache_images, input_files, iter_jsonl, normalize


def _text_records(path: Path) -> Iterator[dict]:
    text = path.read_text(encoding="utf-8")
    blocks = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    if len(blocks) == 1:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) > 1:
            blocks = lines
    for index, block in enumerate(blocks, 1):
        yield {
            "note_id": f"{path.stem}_{index:03d}",
            "title": block.splitlines()[0][:120],
            "description": block,
            "tags": ["IELTS writing"],
            "platform": "text",
        }


def _records(input_path: Path) -> Iterator[tuple[dict, Path]]:
    if input_path.is_dir():
        files = sorted(
            path for path in input_path.iterdir()
            if path.is_file() and path.suffix.lower() in {".jsonl", ".txt", ".text"}
        )
        for path in files:
            yield from _records(path)
        return
    if input_path.is_file() and input_path.suffix.lower() in {".txt", ".text"}:
        for raw in _text_records(input_path):
            yield raw, input_path
        return
    for source_file in input_files(input_path):
        for raw in iter_jsonl(source_file):
            yield raw, source_file


def generate_ideas(
    input_path: Path, output_root: Path, mode: str, model: str,
    api_key_env: str = "OPENAI_API_KEY", limit: Optional[int] = None,
    target_ideas: Optional[int] = None, input_offset: int = 0,
    lesson_offset: int = 0, cache: bool = True, variants_per_idea: int = 4,
    strategies: Optional[list[str]] = None,
) -> dict:
    use_ai = mode == "openai" or (mode == "auto" and ai_available(api_key_env))
    if mode == "openai" and not ai_available(api_key_env):
        raise RuntimeError(f"Idea Generator requires {api_key_env} in openai mode")
    compiler = AICompiler(model, api_key_env) if use_ai else None
    strategies = strategies or ["single_fix_deep", "two_fix_rapid", "payoff_first_reveal"]
    summary = {"stage":"idea_generator", "source_ideas":0, "created":0, "skipped":0, "failed":0,
               "mode":"openai" if use_ai else "demo", "items":[]}
    considered = 0
    for seen, (raw, origin) in enumerate(_records(input_path)):
        if seen < input_offset:
            continue
        if target_ideas is not None and summary["source_ideas"] >= target_ideas:
            break
        if limit is not None and considered >= limit:
            break
        considered += 1
        note = normalize(raw, origin)
        try:
            if cache:
                note = cache_images(note, output_root / "_assets/source_images")
            if compiler:
                extraction = compiler.extract(note)
                if not extraction.suitable:
                    summary["skipped"] += 1
                    summary["items"].append({"source_id":note.source_id,"status":"skipped","reason":extraction.suitability_reason})
                    continue
                lesson = compiler.lesson(extraction)
                base_storyboard = None
            else:
                extraction, lesson, base_storyboard = demo_compile(note, summary["source_ideas"] + lesson_offset)
                if not extraction.suitable:
                    summary["skipped"] += 1
                    summary["items"].append({"source_id":note.source_id,"status":"skipped","reason":extraction.suitability_reason})
                    continue
            summary["source_ideas"] += 1
            for variant_index in range(variants_per_idea):
                strategy = strategies[variant_index % len(strategies)]
                try:
                    if compiler:
                        storyboard = compiler.storyboard(lesson, strategy)
                        if strategy != "single_fix_deep":
                            storyboard = create_storyboard_variant(storyboard, strategy)
                    else:
                        storyboard = create_storyboard_variant(base_storyboard, strategy)
                    remove_question_scenes(storyboard)
                    item_dir = allocate_video_dir(output_root, note.source_id, summary["created"] + 1)
                    record = candidate_document(note, extraction, lesson, storyboard, summary["mode"])
                    record["stage"] = "idea_generator"
                    record["idea_variant"] = {
                        "source_idea_index":summary["source_ideas"],
                        "variant_index":variant_index + 1,
                        "strategy":strategy,
                        "variants_for_source":variants_per_idea,
                    }
                    write_json(item_dir / "video.json", record)
                    summary["created"] += 1
                    summary["items"].append({"source_id":note.source_id,"status":"candidate",
                                             "strategy":strategy,"scene_count":len(storyboard.scenes),
                                             "video_json":str(item_dir / "video.json")})
                except Exception as exc:
                    summary["failed"] += 1
                    summary["items"].append({"source_id":note.source_id,"status":"failed",
                                             "strategy":strategy,"error":str(exc)})
        except Exception as exc:
            summary["failed"] += 1
            summary["items"].append({"source_id":note.source_id,"status":"failed","error":str(exc)})
    return summary
