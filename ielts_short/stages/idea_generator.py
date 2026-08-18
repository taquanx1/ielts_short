from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Iterator, Optional

from ..ai import AICompiler, ai_available, create_storyboard_variant, demo_compile
from ..costs import attributed_llm_usage, merge_llm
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
    api_key: Optional[str] = None, limit: Optional[int] = None,
    target_ideas: Optional[int] = None, input_offset: int = 0,
    lesson_offset: int = 0, cache: bool = True, variants_per_idea: int = 4,
    strategies: Optional[list[str]] = None,
) -> dict:
    use_ai = mode == "openai" or (mode == "auto" and ai_available(api_key))
    if mode == "openai" and not ai_available(api_key):
        raise RuntimeError("Idea Generator requires an OpenAI key in openai mode: set "
                           "openai.api_key in config.yaml (or export the variable named "
                           "by openai.api_key_env)")
    compiler = AICompiler(model, api_key) if use_ai else None
    strategies = strategies or ["single_fix_deep", "two_fix_rapid", "payoff_first_reveal"]
    summary = {"stage":"idea_generator", "source_ideas":0, "created":0, "skipped":0, "failed":0,
               "mode":"openai" if use_ai else "demo", "items":[]}
    started = time.perf_counter()
    # Every priced call this stage makes, including calls spent on source notes
    # that were later skipped or failed — that money was still spent.
    all_llm_records: list[dict] = []
    by_source: list[dict] = []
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
        source_started = time.perf_counter()
        source_records: list[dict] = []   # every priced call for this source note
        shared_records: list[dict] = []   # extract/lesson/hooks — reused by all variants
        source_entry = {"source_id":note.source_id, "status":"candidate", "variants":0,
                        "llm_calls":0, "llm_cost_usd":0.0, "shared_cost_usd":0.0}
        by_source.append(source_entry)
        try:
            if cache:
                note = cache_images(note, output_root / "_assets/source_images")
            if compiler:
                try:
                    extraction = compiler.extract(note)
                finally:
                    # Drain in `finally` so a failed call is still billed.
                    shared_records.extend(compiler.drain_usage())
                if not extraction.suitable:
                    summary["skipped"] += 1
                    summary["items"].append({"source_id":note.source_id,"status":"skipped","reason":extraction.suitability_reason})
                    source_entry["status"] = "skipped"
                    continue
                try:
                    lesson = compiler.lesson(extraction)
                finally:
                    shared_records.extend(compiler.drain_usage())
                base_storyboard = None
            else:
                extraction, lesson, base_storyboard = demo_compile(note, summary["source_ideas"] + lesson_offset)
                if not extraction.suitable:
                    summary["skipped"] += 1
                    summary["items"].append({"source_id":note.source_id,"status":"skipped","reason":extraction.suitability_reason})
                    source_entry["status"] = "skipped"
                    continue
            summary["source_ideas"] += 1
            for variant_index in range(variants_per_idea):
                strategy = strategies[variant_index % len(strategies)]
                own_records: list[dict] = []
                try:
                    if compiler:
                        try:
                            storyboard = compiler.storyboard(lesson, strategy)
                        finally:
                            own_records.extend(compiler.drain_usage())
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
                    record["usage"] = {"llm":attributed_llm_usage(shared_records, own_records,
                                                                 variants_per_idea)}
                    write_json(item_dir / "video.json", record)
                    summary["created"] += 1
                    source_entry["variants"] += 1
                    summary["items"].append({"source_id":note.source_id,"status":"candidate",
                                             "strategy":strategy,"scene_count":len(storyboard.scenes),
                                             "llm_cost_usd":record["usage"]["llm"]["cost_usd"],
                                             "video_json":str(item_dir / "video.json")})
                except Exception as exc:
                    summary["failed"] += 1
                    summary["items"].append({"source_id":note.source_id,"status":"failed",
                                             "strategy":strategy,"error":str(exc)})
                finally:
                    source_records.extend(own_records)
        except Exception as exc:
            summary["failed"] += 1
            summary["items"].append({"source_id":note.source_id,"status":"failed","error":str(exc)})
            source_entry["status"] = "failed"
        finally:
            source_records.extend(shared_records)
            all_llm_records.extend(source_records)
            aggregate = merge_llm(source_records)
            source_entry.update({
                "llm_calls":aggregate["calls"],
                "llm_cost_usd":round(aggregate["cost_usd"], 6),
                "shared_cost_usd":round(merge_llm(shared_records)["cost_usd"], 6),
                "input_tokens":aggregate["input_tokens"],
                "output_tokens":aggregate["output_tokens"],
                "wall_time_seconds":round(time.perf_counter() - source_started, 3),
            })
    llm_usage = merge_llm(all_llm_records)
    llm_usage.setdefault("model", model if use_ai else None)
    if not use_ai:
        llm_usage["note"] = "demo compiler — no LLM calls"
    summary["usage"] = {
        "llm":llm_usage,
        "by_source":by_source,
        "wall_time_seconds":round(time.perf_counter() - started, 3),
    }
    return summary
