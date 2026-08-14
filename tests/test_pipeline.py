import json
from pathlib import Path

import pytest

from ielts_short.ai import DEMO_HOOKS, HOOK_IDEA_SEEDS, demo_compile
from ielts_short.pipeline import candidate_document, remove_question_scenes
from ielts_short.qa import inspect_video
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
    assert len(storyboard.scenes) == 5
    assert all(scene.type != "quiz" for scene in storyboard.scenes)
    assert 30 <= sum(s.duration for s in storyboard.scenes) <= 60


def test_non_writing_is_skipped(tmp_path):
    note = normalize({"note_id":"r1","title":"雅思阅读", "desc":"reading", "tags":[]}, tmp_path / "in.jsonl")
    extraction, _, _ = demo_compile(note)
    assert not extraction.suitable


def test_demo_hooks_are_unique_and_derived_from_seed_bank(tmp_path):
    note = sample_note(tmp_path)
    hooks = [demo_compile(note, variant)[2].scenes[0].title for variant in range(len(DEMO_HOOKS))]
    assert hooks == DEMO_HOOKS
    assert len(set(hooks)) == len(DEMO_HOOKS)
    assert len(HOOK_IDEA_SEEDS) == 10
    assert all(hook not in HOOK_IDEA_SEEDS for hook in hooks)


def test_question_scenes_are_removed_from_generated_storyboards(tmp_path):
    note = sample_note(tmp_path)
    storyboard = demo_compile(note)[2]
    remove_question_scenes(storyboard)
    assert all(scene.type != "quiz" for scene in storyboard.scenes)
    assert sum(scene.duration for scene in storyboard.scenes) >= 30


def test_non_narration_tail_is_less_than_one_second():
    assert narrated_scene_duration(4.0, 0) - 4.0 == pytest.approx(0.2)
    assert narrated_scene_duration(4.0, 1) - 4.0 < 1.0


def test_candidate_metadata_is_centralized(tmp_path):
    note = sample_note(tmp_path)
    extraction, lesson, storyboard = demo_compile(note)
    record = candidate_document(note, extraction, lesson, storyboard, "demo")
    assert record["status"] == "candidate"
    assert record["source"]["source_id"] == "abc123"
    assert record["ranking"]["score"] is None
