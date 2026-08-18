from pathlib import Path

import pytest
from pydantic import ValidationError

from ielts_short.config import OpenAIConfig, load_config


def test_openai_key_comes_from_config_before_the_environment(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-from-environment")
    assert OpenAIConfig(api_key="sk-proj-from-config").resolve_api_key() == "sk-proj-from-config"
    # Falls back to the environment only when api_key is absent or blank.
    assert OpenAIConfig().resolve_api_key() == "sk-from-environment"
    assert OpenAIConfig(api_key=None).resolve_api_key() == "sk-from-environment"


def test_openai_api_key_also_accepts_an_environment_variable_name(monkeypatch):
    monkeypatch.setenv("MY_CUSTOM_OPENAI_KEY", "sk-indirect")
    assert OpenAIConfig(api_key="MY_CUSTOM_OPENAI_KEY").resolve_api_key() == "sk-indirect"


def test_openai_key_is_none_when_nothing_is_configured(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert OpenAIConfig().resolve_api_key() is None


def test_load_project_config():
    config = load_config(Path("config.example.yaml"))
    assert config.elevenlabs.voice_id == "ZF6FPAbjXT4488VcRRnw"
    assert config.elevenlabs.speech_speed == 1.07
    assert config.openai.model == "gpt-5-mini"
    assert config.openai.api_key is None          # example config ships without a secret
    assert config.openai.api_key_env == "OPENAI_API_KEY"
    assert config.retention_optimizer.enabled
    assert config.idea_generator.ideas == 10
    assert config.idea_generator.variants_per_idea == 3
    assert config.idea_generator.strategies == ["single_fix_deep", "two_fix_rapid", "payoff_first_reveal"]
    assert config.idea_generator.input == Path("data/xhs")
    assert config.retention_optimizer.top_n == 3
    assert config.renderer.output == Path("outputs/03_rendered")
    assert config.renderer.engine == "web"
    assert config.renderer.max_duration_seconds == 30.0
    assert config.renderer.hook_variants == 3
    assert config.renderer.fps == 30


def test_rejects_invalid_speech_speed(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("elevenlabs:\n  voice_id: test\n  speech_speed: 2\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(path)


def test_rejects_duration_cap_over_thirty(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text(
        "elevenlabs:\n  voice_id: test\nrenderer:\n  max_duration_seconds: 45\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        load_config(path)
