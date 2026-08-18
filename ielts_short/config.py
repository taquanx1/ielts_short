from __future__ import annotations

import os
import re
from pathlib import Path
from typing import List, Literal, Optional

import yaml
from pydantic import BaseModel, Field


def _resolve_secret(value: Optional[str]) -> Optional[str]:
    """Accept a literal key, or the name of an environment variable holding one.

    A bare identifier (``OPENAI_API_KEY``) is looked up in the environment;
    anything else (``sk-proj-…``, which contains hyphens) is used verbatim.
    """
    if not value:
        return None
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
        return os.getenv(value)
    return value


class OpenAIConfig(BaseModel):
    model: str = "gpt-5-mini"
    # Preferred: the key itself, in a gitignored config.yaml. Falls back to
    # api_key_env so existing environment-based setups keep working.
    api_key: Optional[str] = None
    api_key_env: str = "OPENAI_API_KEY"

    def resolve_api_key(self) -> Optional[str]:
        return _resolve_secret(self.api_key) or os.getenv(self.api_key_env)


class ElevenLabsConfig(BaseModel):
    api_key_env: str = "ELEVENLABS_API_KEY"
    voice_id: str
    model: str = "eleven_flash_v2_5"
    output_format: str = "mp3_44100_128"
    speech_speed: float = Field(default=1.07, ge=0.7, le=1.2)
    stability: float = Field(default=0.6, ge=0, le=1)
    similarity_boost: float = Field(default=0.75, ge=0, le=1)
    style: float = Field(default=0.1, ge=0, le=1)
    use_speaker_boost: bool = True
    flash_cost_per_1000_characters_usd: float = Field(default=0.05, ge=0)
    standard_cost_per_1000_characters_usd: float = Field(default=0.10, ge=0)


class RetentionOptimizerConfig(BaseModel):
    enabled: bool = True
    input: Path = Path("./outputs/01_ideas")
    output: Path = Path("./outputs/02_optimized")
    top_n: int = Field(default=3, ge=1)
    rounds: int = Field(default=2, ge=1, le=3)
    population_size: int = Field(default=12, ge=2, le=12)


class IdeaGeneratorConfig(BaseModel):
    input: Path = Path("./data/xhs")
    output: Path = Path("./outputs/01_ideas")
    language: str = "en"
    mode: Literal["auto", "openai", "demo"] = "auto"
    ideas: int = Field(default=10, ge=1)
    variants_per_idea: int = Field(default=3, ge=1, le=5)
    strategies: List[str] = Field(default_factory=lambda: [
        "single_fix_deep", "two_fix_rapid", "payoff_first_reveal",
    ])
    limit: Optional[int] = Field(default=None, ge=1)
    input_offset: int = Field(default=0, ge=0)
    lesson_offset: int = Field(default=0, ge=0)
    cache_images: bool = True


class RendererConfig(BaseModel):
    input: Path = Path("./outputs/02_optimized")
    output: Path = Path("./outputs/03_rendered")
    language: str = "en"
    engine: Literal["web"] = "web"
    max_duration_seconds: float = Field(default=30.0, ge=10, le=30)
    target_duration_seconds: float = Field(default=26.0, ge=10, le=30)
    hook_variants: int = Field(default=3, ge=1, le=3)
    fps: int = Field(default=30, ge=24, le=60)


class AppConfig(BaseModel):
    workspace: Path = Path("./outputs")
    openai: OpenAIConfig = Field(default_factory=OpenAIConfig)
    elevenlabs: ElevenLabsConfig
    idea_generator: IdeaGeneratorConfig = Field(default_factory=IdeaGeneratorConfig)
    retention_optimizer: RetentionOptimizerConfig = Field(default_factory=RetentionOptimizerConfig)
    renderer: RendererConfig = Field(default_factory=RendererConfig)


def load_config(path: Path) -> AppConfig:
    if not path.is_file():
        raise FileNotFoundError(f"Config file not found: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return AppConfig.model_validate(raw)
