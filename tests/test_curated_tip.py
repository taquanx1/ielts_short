import json
from pathlib import Path

from ielts_short.ai import compile_curated_tip
from ielts_short.models import narration_word_count
from ielts_short.source import normalize

DATASET = Path(__file__).resolve().parents[1] / "ielts_band6_to_7_top20_tips.jsonl"


def test_curated_records_compile_to_annotation_storyboards():
    raw = json.loads(DATASET.read_text(encoding="utf-8").splitlines()[0])
    note = normalize(raw, DATASET)
    extraction, lesson, storyboard = compile_curated_tip(note)
    assert extraction.suitable
    assert len(lesson.hook_variants) == 3
    assert [scene.type for scene in storyboard.scenes] == [
        "hook_payoff", "essay_annotate", "fix_reveal", "summary_payoff", "cta_loop",
    ]
    assert sum(scene.duration for scene in storyboard.scenes) <= 30
    assert narration_word_count(storyboard) <= 78
    annotate = storyboard.scenes[1]
    assert all(span.text in annotate.paragraph for span in annotate.annotations)
    fix = storyboard.scenes[2]
    assert fix.category == "task_response"
