from pathlib import Path

from ielts_short.ai import demo_compile
from ielts_short.pipeline import candidate_document
from ielts_short.retention_optimizer import (
    extract_features, grounding_guardian, mutate, optimize_video, run_critics,
)
from ielts_short.source import normalize


def _record():
    note = normalize({"note_id":"opt", "title":"雅思写作", "tags":["写作"]}, Path("input.jsonl"))
    extraction, lesson, storyboard = demo_compile(note)
    return candidate_document(note, extraction, lesson, storyboard, "demo")


def test_optimizer_preserves_grounded_lesson_and_builds_audit():
    original = _record()
    optimized, report, rounds = optimize_video(original, rounds=2, population_size=4)
    valid, problems = grounding_guardian(original, optimized)
    assert valid, problems
    assert optimized["status"] == "optimized_candidate"
    assert optimized["ranking"]["retention_prediction"]["prediction_type"] == "HEURISTIC_PROXY_NOT_CALIBRATED"
    assert len(rounds) == 2
    assert report["preview_evaluation"]["status"] == "not_run"


def test_features_track_motion_and_payoff_time():
    features = extract_features(_record())
    assert features["global"]["time_to_payoff"] == 0.0
    assert all("reveal_events" in scene for scene in features["scenes"])
    critics = run_critics(features)
    assert set(critics) == {"hook", "pacing", "cognitive", "motion", "narrative", "grounding"}


def test_cta_compress_never_adds_time_back():
    record = _record()
    before = sum(scene["duration"] for scene in record["storyboard"]["scenes"])
    child = mutate(record, "CTA_COMPRESS")
    after = sum(scene["duration"] for scene in child["storyboard"]["scenes"])
    assert after <= before


def test_hook_archetype_swap_uses_lesson_variants():
    record = _record()
    child = mutate(record, "HOOK_ARCHETYPE_SWAP")
    hook = child["storyboard"]["scenes"][0]
    assert hook["archetype"] != record["storyboard"]["scenes"][0]["archetype"]
    variants = {v["narration"] for v in record["lesson"]["hook_variants"]}
    assert hook["narration"] in variants


def test_guardian_rejects_dropped_examples():
    original = _record()
    broken = mutate(original, "CONSERVATIVE")
    for scene in broken["storyboard"]["scenes"]:
        for key in ("paragraph", "original", "before", "strikethrough_text", "narration"):
            if key in scene:
                scene[key] = "Something unrelated."
        for span in scene.get("annotations", []):
            span["text"] = "Something unrelated."
    valid, problems = grounding_guardian(original, broken)
    assert not valid
    assert any("weak_example" in problem for problem in problems)
