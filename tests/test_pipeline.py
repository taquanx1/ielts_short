import json
from pathlib import Path

import pytest

from ielts_short.ai import build_hook_variants, category_for, demo_compile
from ielts_short.pipeline import candidate_document, remove_question_scenes
from ielts_short.render import narrated_scene_duration
from ielts_short.source import normalize


def sample_note(tmp_path: Path):
    raw = {
        "note_id":"abc123", "title":"雅思写作技巧", "desc":"大作文论点",
        "tags":["雅思写作"], "photos":[],
        "comments":[{"content":"How can I develop this idea?","like_count":9,"replies":[]}],
        "metadata":{"interaction":{"liked_count":10,"collected_count":20,"share_count":3,"comment_count":1}},
    }
    return normalize(raw, tmp_path / "input.jsonl")


def test_normalization_and_storyboard(tmp_path):
    note = sample_note(tmp_path)
    assert note.engagement.saves == 20
    assert note.comments[0].content.startswith("How")
    extraction, lesson, storyboard = demo_compile(note)
    assert extraction.suitable
    assert lesson.example_language == "en"
    assert len(lesson.hook_variants) == 3
    assert [scene.type for scene in storyboard.scenes] == [
        "hook_payoff", "essay_annotate", "fix_reveal", "summary_payoff", "cta_loop",
    ]
    assert 15 <= sum(s.duration for s in storyboard.scenes) <= 30


def test_non_writing_is_skipped(tmp_path):
    note = normalize({"note_id":"r1","title":"雅思阅读", "desc":"reading", "tags":[]}, tmp_path / "in.jsonl")
    extraction, _, _ = demo_compile(note)
    assert not extraction.suitable


def test_hook_variants_cover_all_archetypes():
    variants = build_hook_variants("cohesion")
    assert [v.archetype for v in variants] == ["direct_value", "curiosity_gap", "contrarian"]
    assert all(len(v.narration.split()) <= 12 for v in variants)
    # The contrarian foil never dismisses the skill actually being fixed.
    grammar_variants = build_hook_variants("grammar")
    assert "grammar isn't" not in grammar_variants[2].narration.lower()


def test_category_mapping():
    assert category_for("Task Response") == "task_response"
    assert category_for("Coherence & Cohesion") == "cohesion"
    assert category_for("Lexical Resource") == "vocabulary"
    assert category_for("Grammatical Range") == "grammar"


def test_hook_payoff_visible_from_frame_zero(tmp_path):
    _, lesson, storyboard = demo_compile(sample_note(tmp_path))
    hook = storyboard.scenes[0]
    assert hook.type == "hook_payoff"
    assert hook.paragraph == lesson.weak_example
    assert hook.duration <= 3.0
    assert len(hook.narration.split()) <= 12


def test_question_scenes_are_removed_without_inflation(tmp_path):
    storyboard = demo_compile(sample_note(tmp_path))[2]
    before = sum(scene.duration for scene in storyboard.scenes)
    remove_question_scenes(storyboard)
    assert sum(scene.duration for scene in storyboard.scenes) == before
    assert storyboard.duration_target <= 30


def test_non_narration_tail_is_small():
    assert narrated_scene_duration(4.0, 0) - 4.0 == pytest.approx(0.1)
    assert narrated_scene_duration(4.0, 1) - 4.0 == pytest.approx(0.35)


def test_candidate_metadata_is_centralized(tmp_path):
    note = sample_note(tmp_path)
    extraction, lesson, storyboard = demo_compile(note)
    record = candidate_document(note, extraction, lesson, storyboard, "demo")
    assert record["status"] == "candidate"
    assert record["source"]["source_id"] == "abc123"
    assert record["ranking"]["score"] is None
