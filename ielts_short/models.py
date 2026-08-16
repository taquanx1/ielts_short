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


class LessonPlan(BaseModel):
    learning_objective: str
    target_level: str = "Band 5.5-7"
    hook: str
    concept: str
    weak_example: str
    strong_example: str
    retrieval_question: str
    grounded_claims: List[GroundedClaim] = Field(default_factory=list)
    instruction_language: str = "en"
    example_language: Literal["en"] = "en"


class BaseScene(BaseModel):
    id: str
    duration: float = Field(ge=0.8, le=12)
    narration: str


class TitleCard(BaseScene):
    type: Literal["title_card"]
    title: str
    subtitle: str = ""


class SentenceHighlight(BaseScene):
    type: Literal["sentence_highlight"]
    text: str
    highlight: str


class ReasoningChain(BaseScene):
    type: Literal["reasoning_chain"]
    nodes: List[str] = Field(min_length=2, max_length=4)


class BeforeAfter(BaseScene):
    type: Literal["before_after"]
    before: str
    after: str


class Quiz(BaseScene):
    type: Literal["quiz"]
    question: str
    answers: List[str] = Field(min_length=2, max_length=3)
    correct_index: int = 0


class CTA(BaseScene):
    type: Literal["cta"]
    title: str
    subtitle: str = ""


Scene = Union[TitleCard, SentenceHighlight, ReasoningChain, BeforeAfter, Quiz, CTA]


class Storyboard(BaseModel):
    version: Literal["1.0"] = "1.0"
    duration_target: float = Field(ge=30, le=60)
    aspect_ratio: Literal["9:16"] = "9:16"
    scenes: List[Scene] = Field(min_length=4, max_length=12)

    @model_validator(mode="after")
    def validate_timing(self):
        total = sum(s.duration for s in self.scenes)
        if not 19.5 <= total <= 60.5:
            raise ValueError(f"planned scene duration total must be 20-60 seconds, got {total}")
        self.duration_target = total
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
