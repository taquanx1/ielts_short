from pathlib import Path

import pytest
from pydantic import ValidationError

from ielts_short.config import load_config


def test_load_project_config():
    config = load_config(Path("config.example.yaml"))
    assert config.elevenlabs.voice_id == "ZF6FPAbjXT4488VcRRnw"
    assert config.elevenlabs.speech_speed == 1.0
    assert config.openai.model == "gpt-5-mini"
    assert config.retention_optimizer.enabled
    assert config.idea_generator.ideas == 10
    assert config.idea_generator.variants_per_idea == 4
    assert config.idea_generator.input == Path("data/xhs")
    assert config.retention_optimizer.top_n == 3
    assert config.renderer.output == Path("outputs/03_rendered")


def test_rejects_invalid_speech_speed(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("elevenlabs:\n  voice_id: test\n  speech_speed: 2\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(path)
