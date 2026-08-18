from __future__ import annotations

from pathlib import Path

from .config import AppConfig
from .costs import build_cost_report
from .pipeline import write_json
from .stages.idea_generator import generate_ideas
from .stages.optimizer import optimize_and_rank
from .stages.renderer import render_ranked


def run_all(config: AppConfig, input_path: Path, output_root: Path, mode: str,
            idea_count: int, top_n: int, input_offset: int = 0) -> dict:
    ideas_root = output_root / "01_ideas"
    optimized_root = output_root / "02_optimized"
    rendered_root = output_root / "03_rendered"
    ideas = generate_ideas(
        input_path, ideas_root, mode, config.openai.model, config.openai.resolve_api_key(),
        limit=config.idea_generator.limit, target_ideas=idea_count, input_offset=input_offset,
        lesson_offset=config.idea_generator.lesson_offset,
        cache=config.idea_generator.cache_images,
        variants_per_idea=config.idea_generator.variants_per_idea,
        strategies=config.idea_generator.strategies,
    )
    optimized = optimize_and_rank(
        ideas_root, optimized_root, top_n,
        config.retention_optimizer.rounds, config.retention_optimizer.population_size,
    )
    rendered = render_ranked(
        optimized_root, rendered_root, config.elevenlabs.voice_id,
        config.elevenlabs.model, config.elevenlabs.speech_speed, config.elevenlabs,
    )
    cost = build_cost_report(
        config,
        invocation={
            "input":str(input_path), "output":str(output_root), "mode":mode,
            "ideas":idea_count, "variants_per_idea":config.idea_generator.variants_per_idea,
            "top_n":top_n, "input_offset":input_offset,
            "limit":config.idea_generator.limit,
        },
        ideas=ideas, optimized=optimized, rendered=rendered,
    )
    cost_path = output_root / "cost.json"
    write_json(cost_path, cost)
    return {"pipeline":"complete", "workspace":str(output_root),
            "idea_generator":ideas, "optimizer":optimized, "renderer":rendered,
            "cost":{"file":str(cost_path), **cost["totals"]}}
