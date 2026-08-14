from pathlib import Path

from ielts_short.ai import demo_compile
from ielts_short.pipeline import candidate_document
from ielts_short.retention_optimizer import grounding_guardian, optimize_video
from ielts_short.source import normalize


def test_optimizer_preserves_grounded_lesson_and_builds_audit():
    note = normalize({"note_id":"opt", "title":"雅思写作", "tags":["写作"]}, Path("input.jsonl"))
    extraction, lesson, storyboard = demo_compile(note)
    original = candidate_document(note, extraction, lesson, storyboard, "demo")
    optimized, report, rounds = optimize_video(original, rounds=2, population_size=4)
    valid, problems = grounding_guardian(original, optimized)
    assert valid, problems
    assert optimized["status"] == "optimized_candidate"
    assert optimized["ranking"]["retention_prediction"]["prediction_type"] == "HEURISTIC_PROXY_NOT_CALIBRATED"
    assert len(rounds) == 2
    assert report["preview_evaluation"]["status"] == "not_run"
