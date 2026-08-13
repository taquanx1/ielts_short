import json
from pathlib import Path

from ielts_short.ai import demo_compile
from ielts_short.qa import inspect_video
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
    assert len(storyboard.scenes) == 6
    assert 30 <= sum(s.duration for s in storyboard.scenes) <= 60


def test_non_writing_is_skipped(tmp_path):
    note = normalize({"note_id":"r1","title":"雅思阅读", "desc":"reading", "tags":[]}, tmp_path / "in.jsonl")
    extraction, _, _ = demo_compile(note)
    assert not extraction.suitable

