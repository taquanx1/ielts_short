from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional

import yaml
from pydantic import BaseModel, Field


class OpenAIConfig(BaseModel):
    model: str = "gpt-5-mini"
    api_key_env: str = "OPENAI_API_KEY"


class ElevenLabsConfig(BaseModel):
    api_key_env: str = "ELEVENLABS_API_KEY"
    voice_id: str
    model: str = "eleven_flash_v2_5"
    output_format: str = "mp3_44100_128"
    speech_speed: float = Field(default=1.0, ge=0.7, le=1.2)
    stability: float = Field(default=0.6, ge=0, le=1)
    similarity_boost: float = Field(default=0.75, ge=0, le=1)
    style: float = Field(default=0.1, ge=0, le=1)
    use_speaker_boost: bool = True
    flash_cost_per_1000_characters_usd: float = Field(default=0.05, ge=0)
    standard_cost_per_1000_characters_usd: float = Field(default=0.10, ge=0)


class RetentionOptimizerConfig(BaseModel):
    enabled: bool = True
    rounds: int = Field(default=2, ge=1, le=3)
    population_size: int = Field(default=12, ge=2, le=12)


class AppConfig(BaseModel):
    input: Path = Path("./data/xhs")
    output: Path = Path("./outputs")
    language: str = "en"
    mode: Literal["auto", "openai", "demo"] = "auto"
    videos: Optional[int] = Field(default=None, ge=1)
    limit: Optional[int] = Field(default=None, ge=1)
    lesson_offset: int = Field(default=0, ge=0)
    input_offset: int = Field(default=0, ge=0)
    cache_images: bool = True
    openai: OpenAIConfig = Field(default_factory=OpenAIConfig)
    elevenlabs: ElevenLabsConfig
    retention_optimizer: RetentionOptimizerConfig = Field(default_factory=RetentionOptimizerConfig)


def load_config(path: Path) -> AppConfig:
    if not path.is_file():
        raise FileNotFoundError(f"Config file not found: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return AppConfig.model_validate(raw)
