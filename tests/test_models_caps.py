import pytest
from pydantic import ValidationError

from ielts_short.models import EssayAnnotate, Storyboard, narration_word_count


def _scene(scene_id, scene_type, duration, **extra):
    base = {"id": scene_id, "type": scene_type, "duration": duration, "narration": "Short line."}
    base.update(extra)
    return base


def _valid_scenes():
    weak = "Technology helps students learn better."
    return [
        _scene("s1", "hook_payoff", 2.5, paragraph=weak, strikethrough_text=weak,
               corrected_text="Recorded lectures let students replay explanations."),
        _scene("s2", "essay_annotate", 5,
               paragraph=weak,
               annotations=[{"index": 1, "text": weak, "category": "task_response"}]),
        _scene("s3", "fix_reveal", 6, annotation_index=1, category="task_response",
               original=weak, corrected="Recorded lectures let students replay explanations.",
               explanation="Name a group, action, and result."),
        _scene("s4", "summary_payoff", 4, before=weak, after="Recorded lectures help."),
        _scene("s5", "cta_loop", 3, title="Practice free"),
    ]


def test_valid_storyboard_passes():
    storyboard = Storyboard(duration_target=20.5, scenes=_valid_scenes())
    assert storyboard.duration_target == pytest.approx(20.5)
    assert narration_word_count(storyboard) <= 78


def test_scene_longer_than_nine_seconds_rejected():
    scenes = _valid_scenes()
    scenes[2]["duration"] = 9.6
    with pytest.raises(ValidationError):
        Storyboard(duration_target=23.5, scenes=scenes)


def test_total_over_thirty_seconds_rejected():
    scenes = _valid_scenes()
    for scene in scenes:
        scene["duration"] = 7
    with pytest.raises(ValidationError):
        Storyboard(duration_target=30, scenes=scenes)


def test_annotation_must_be_paragraph_substring():
    with pytest.raises(ValidationError):
        EssayAnnotate(
            id="s2", type="essay_annotate", duration=5, narration="x",
            paragraph="Technology helps students learn better.",
            annotations=[{"index": 1, "text": "Not in the paragraph", "category": "grammar"}],
        )
