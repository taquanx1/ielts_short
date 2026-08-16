import json
from pathlib import Path
from unittest.mock import patch

from ielts_short.models import QAReport
from ielts_short.stages.idea_generator import generate_ideas
from ielts_short.stages.optimizer import optimize_and_rank
from ielts_short.stages.renderer import render_ranked


def test_optimizer_finishes_every_candidate_before_selecting_top_three(tmp_path):
    ideas_root = tmp_path / "01_ideas"
    optimized_root = tmp_path / "02_optimized"
    completed = []

    for index, score in enumerate((12.0, 91.0, 34.0, 77.0, 55.0), 1):
        candidate_dir = ideas_root / f"video_{index:03d}"
        candidate_dir.mkdir(parents=True)
        (candidate_dir / "video.json").write_text(
            json.dumps({"source":{"source_id":f"idea_{index}"}, "test_score":score}),
            encoding="utf-8",
        )

    def fake_optimize(original, rounds, population_size):
        completed.append(original["source"]["source_id"])
        optimized = dict(original)
        optimized["ranking"] = {"score":original["test_score"]}
        return optimized, {}, []

    def guarded_write(path, payload):
        # No ranked winner may be emitted while another candidate is unoptimized.
        if path.name == "video.json":
            assert len(completed) == 5
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")

    with patch("ielts_short.stages.optimizer.optimize_video", fake_optimize), \
         patch("ielts_short.stages.optimizer.write_json", guarded_write):
        result = optimize_and_rank(ideas_root, optimized_root, top_n=3)

    assert completed == [f"idea_{index}" for index in range(1, 6)]
    assert result["candidates"] == 5
    assert result["selected"] == 3
    winners = json.loads((optimized_root / "ranking.json").read_text())["winners"]
    assert [winner["source_id"] for winner in winners] == ["idea_2", "idea_4", "idea_5"]


def test_text_ideas_are_ranked_and_only_top_n_reach_renderer(tmp_path):
    source = tmp_path / "ideas.text"
    source.write_text(
        "Develop one IELTS writing argument with a cause and consequence.\n\n"
        "Use one precise example to support an IELTS paragraph.\n\n"
        "Write a clear IELTS thesis with a direct position.",
        encoding="utf-8",
    )
    ideas_root = tmp_path / "01_ideas"
    optimized_root = tmp_path / "02_optimized"
    rendered_root = tmp_path / "03_rendered"

    ideas = generate_ideas(source, ideas_root, "demo", "unused", target_ideas=3, cache=False,
                           variants_per_idea=2,
                           strategies=["single_fix_deep", "two_fix_rapid"])
    assert ideas["source_ideas"] == 3
    assert ideas["created"] == 6
    assert len(list(ideas_root.glob("video_*/video.json"))) == 6

    optimized = optimize_and_rank(ideas_root, optimized_root, top_n=2)
    assert optimized["candidates"] == 6
    assert optimized["selected"] == 2
    winners = sorted(optimized_root.glob("rank_*/video.json"))
    assert len(winners) == 2
    assert [json.loads(path.read_text())["ranking"]["rank"] for path in winners] == [1, 2]

    def fake_render_variants(storyboard, hook_variants, item_dir, *args):
        infos = []
        for variant in hook_variants:
            final = item_dir / f"variant_{variant['archetype']}" / "final.mp4"
            final.parent.mkdir(parents=True, exist_ok=True)
            final.write_bytes(b"video")
            infos.append({"id": variant["archetype"], "archetype": variant["archetype"],
                          "hook_narration": variant["narration"],
                          "onscreen_hook": variant.get("onscreen_hook", ""),
                          "file": str(final.relative_to(item_dir)), "duration_s": 24.0})
        usage = {"characters":0, "estimated_cost_usd":0, "maximum_non_narration_seconds":.35}
        return usage, infos

    with patch("ielts_short.stages.renderer.render_hook_variants", fake_render_variants), \
         patch("ielts_short.stages.renderer.inspect_video", lambda *_: QAReport(status="pass", checks={})):
        rendered = render_ranked(optimized_root, rendered_root, "voice", "model", 1.0)
    assert rendered["success"] == 2
    assert len(list(rendered_root.glob("video_*/variant_*/final.mp4"))) == 6
    assert len(list(rendered_root.glob("video_*/manifest.json"))) == 2
    manifest = json.loads(next(rendered_root.glob("video_*/manifest.json")).read_text())
    assert [v["archetype"] for v in manifest["variants"]] == ["direct_value", "curiosity_gap", "contrarian"]
    assert len(list(rendered_root.glob("video_*/video.json"))) == 2
