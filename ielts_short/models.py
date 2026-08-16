from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, Union
from pydantic import BaseModel, Field, model_validator


class Engagement(BaseModel):
    likes: int = 0
    saves: int = 0
    shares: int = 0
    comments: int = 0


class SourceComment(BaseModel):
    content: str
    like_count: int = 0


class SourceNote(BaseModel):
    source_id: str
    source_url: str = ""
    title: str = ""
    description: str = ""
    tags: List[str] = Field(default_factory=list)
    image_paths: List[str] = Field(default_factory=list)
    image_urls: List[str] = Field(default_factory=list)
    comments: List[SourceComment] = Field(default_factory=list)
    engagement: Engagement = Field(default_factory=Engagement)
    provenance: Dict[str, str] = Field(default_factory=dict)
    curated_content: Dict[str, Any] = Field(default_factory=dict)


class VideoAngle(BaseModel):
    angle: str
    strength: float = Field(ge=0, le=1)


class Extraction(BaseModel):
    suitable: bool
    suitability_reason: str
    source_topic: str
    source_claims: List[str] = Field(default_factory=list)
    techniques: List[str] = Field(default_factory=list)
    examples: List[str] = Field(default_factory=list)
    student_questions: List[str] = Field(default_factory=list)
    potential_video_angles: List[VideoAngle] = Field(default_factory=list)


class GroundedClaim(BaseModel):
    claim: str
    status: Literal["supported", "unsupported", "uncertain"]
    action: Literal["teach", "do_not_teach", "qualify"]
    rationale: str


HookArchetype = Literal["direct_value", "curiosity_gap", "contrarian"]
FixCategory = Literal["grammar", "cohesion", "vocabulary", "task_response"]


class HookVariant(BaseModel):
    archetype: HookArchetype
    narration: str
    onscreen_hook: str


class LessonPlan(BaseModel):
    learning_objective: str
    target_level: str = "Band 5.5-7"
    hook: str
    concept: str
    weak_example: str
    strong_example: str
    retrieval_question: str
    hook_variants: List[HookVariant] = Field(default_factory=list)
    grounded_claims: List[GroundedClaim] = Field(default_factory=list)
    instruction_language: str = "en"
    example_language: Literal["en"] = "en"


class AnnotationSpan(BaseModel):
    index: int = Field(ge=1, le=3)
    text: str
    category: FixCategory


class BaseScene(BaseModel):
    id: str
    # Planned durations should stay ≤7s (the pacing critic enforces it); the cap
    # leaves headroom because rendering overwrites duration with measured speech.
    duration: float = Field(ge=0.8, le=9)
    narration: str


class HookPayoff(BaseScene):
    """Scene 1: the payoff is already on screen at frame 0 — strikethrough + fix."""
    type: Literal["hook_payoff"]
    paragraph: str
    strikethrough_text: str
    corrected_text: str
    band_chip: str = "Band 6 → 7"
    onscreen_hook: str = ""
    archetype: HookArchetype = "direct_value"


class EssayAnnotate(BaseScene):
    """The annotated student paragraph with colored numbered underlines."""
    type: Literal["essay_annotate"]
    paragraph: str
    annotations: List[AnnotationSpan] = Field(min_length=1, max_length=3)
    focus_index: int = 1
    open_loop: Optional[str] = None

    @model_validator(mode="after")
    def validate_spans(self):
        for span in self.annotations:
            if span.text not in self.paragraph:
                raise ValueError(f"annotation text {span.text!r} is not a substring of the paragraph")
        return self


class FixReveal(BaseScene):
    """Examiner-note card: red strikethrough original → green corrected text."""
    type: Literal["fix_reveal"]
    annotation_index: int = Field(ge=1, le=3)
    category: FixCategory
    original: str
    corrected: str
    explanation: str
    also_accepted: Optional[str] = None


class SummaryPayoff(BaseScene):
    type: Literal["summary_payoff"]
    before: str
    after: str
    band_from: float = 6.0
    band_to: float = 7.0


class CTALoop(BaseScene):
    type: Literal["cta_loop"]
    title: str
    subtitle: str = ""
    loop_cut_seconds: float = Field(default=0.3, ge=0.0, le=1.0)


Scene = Union[HookPayoff, EssayAnnotate, FixReveal, SummaryPayoff, CTALoop]

MAX_TOTAL_SECONDS = 30.0
MAX_NARRATION_WORDS = 78


def narration_word_count(storyboard: "Storyboard") -> int:
    return sum(len(scene.narration.split()) for scene in storyboard.scenes)


class Storyboard(BaseModel):
    version: Literal["1.0"] = "1.0"
    duration_target: float = Field(ge=15, le=MAX_TOTAL_SECONDS)
    aspect_ratio: Literal["9:16"] = "9:16"
    scenes: List[Scene] = Field(min_length=3, max_length=8)

    @model_validator(mode="after")
    def validate_timing(self):
        total = sum(s.duration for s in self.scenes)
        if not 14.5 <= total <= MAX_TOTAL_SECONDS + 0.5:
            raise ValueError(f"planned scene duration total must be 15-30 seconds, got {total}")
        self.duration_target = min(total, MAX_TOTAL_SECONDS)
        return self


class QAIssue(BaseModel):
    scene_id: Optional[str] = None
    code: str
    message: str
    repair: Optional[str] = None


class QAReport(BaseModel):
    status: Literal["pass", "fail", "needs_review"]
    checks: Dict[str, str]
    issues: List[QAIssue] = Field(default_factory=list)
