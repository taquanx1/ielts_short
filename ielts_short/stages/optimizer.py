from __future__ import annotations

import json
import time
from pathlib import Path

from ..costs import empty_llm_usage
from ..pipeline import write_json
from ..retention_optimizer import optimize_video


def _candidate_paths(root: Path):
    if root.is_file():
        yield root
    else:
        # Stage 1 normally uses video_*/video.json, but recursive discovery keeps
        # Stage 2 correct if candidates are grouped into source subdirectories.
        yield from sorted(root.rglob("video.json"))


def _optimize_all_candidates(input_root: Path, rounds: int,
                             population_size: int) -> tuple[list[dict], list[dict]]:
    """Finish optimization for the full input batch before ranking any item."""
    evaluated = []
    failures = []
    for path in _candidate_paths(input_root):
        try:
            original = json.loads(path.read_text(encoding="utf-8"))
            optimized, report, generations = optimize_video(original, rounds, population_size)
            evaluated.append({"source":path, "original":original, "optimized":optimized,
                              "report":report, "generations":generations,
                              "score":optimized["ranking"]["score"]})
        except Exception as exc:
            failures.append({"video_json":str(path), "error":str(exc)})
    return evaluated, failures


def optimize_and_rank(input_root: Path, output_root: Path, top_n: int,
                      rounds: int = 2, population_size: int = 12) -> dict:
    started = time.perf_counter()
    # Phase 1: every candidate receives the complete evolutionary optimization.
    evaluated, failures = _optimize_all_candidates(input_root, rounds, population_size)

    # Phase 2: only after the batch is complete do we rank globally and select.
    evaluated.sort(key=lambda item:item["score"], reverse=True)
    winners = evaluated[:top_n]
    items = []
    for rank, item in enumerate(winners, 1):
        source_id = item["optimized"]["source"]["source_id"]
        target = output_root / f"rank_{rank:03d}_{source_id}"
        record = item["optimized"]
        record["status"] = "optimized"
        record["stage"] = "optimizer"
        record["ranking"]["rank"] = rank
        record["ranking"]["global_candidate_count"] = len(evaluated)
        record["ranking"]["source_video_json"] = str(item["source"].resolve())
        write_json(target / "video.json", record)
        audit = target / "optimization"
        write_json(audit / "original.json", item["original"])
        for generation in item["generations"]:
            generation_dir = audit / f"gen_{generation['generation']:02d}"
            for index, candidate in enumerate(generation["candidates"], 1):
                write_json(generation_dir / f"candidate_{index:02d}.json", candidate)
            write_json(generation_dir / "scores.json", {
                "generation":generation["generation"], "rejected":generation["rejected"],
                "scores":generation["scores"],
            })
        write_json(audit / "optimization_report.json", item["report"])
        items.append({"rank":rank,"source_id":source_id,"score":item["score"],
                      "video_json":str(target / "video.json")})
    write_json(output_root / "ranking.json", {
        "candidate_count":len(evaluated), "top_n":top_n, "winners":items,
        "filtered_out":[{"source_id":item["optimized"]["source"]["source_id"],"score":item["score"]} for item in evaluated[top_n:]],
        "failures":failures,
    })
    return {"stage":"optimizer", "candidates":len(evaluated), "selected":len(winners),
            "filtered":max(0,len(evaluated)-len(winners)), "failed":len(failures), "items":items,
            "usage":{"llm":empty_llm_usage(note="heuristic critics and mutations only"),
                     "cost_usd":0.0,
                     "wall_time_seconds":round(time.perf_counter() - started, 3)}}
