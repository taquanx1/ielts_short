from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Type, TypeVar

from openai import OpenAI
from pydantic import BaseModel

from .knowledge import ground_claims
from .models import Extraction, LessonPlan, SourceNote, Storyboard, VideoAngle

T = TypeVar("T", bound=BaseModel)


class AICompiler:
    def __init__(self, model: str = "gpt-5-mini"):
        self.client = OpenAI()
        self.model = model

    def _parse(self, schema: Type[T], instructions: str, content: list[dict]) -> T:
        response = self.client.responses.parse(
            model=self.model,
            instructions=instructions,
            input=[{"role": "user", "content": content}],
            text_format=schema,
        )
        if response.output_parsed is None:
            raise RuntimeError("Model returned no structured output")
        return response.output_parsed

    def extract(self, note: SourceNote) -> Extraction:
        payload = note.model_dump(exclude={"image_paths"})
        content = [{"type": "input_text", "text": json.dumps(payload, ensure_ascii=False)}]
        for image_path in note.image_paths[:8]:
            path = Path(image_path)
            mime = "image/png" if path.suffix.lower() == ".png" else "image/webp"
            content.append({"type": "input_image", "image_url": f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"})
        return self._parse(Extraction, EXTRACTION_PROMPT, content)

    def lesson(self, extraction: Extraction) -> LessonPlan:
        lesson = self._parse(LessonPlan, LESSON_PROMPT, [{"type": "input_text", "text": extraction.model_dump_json()}])
        return lesson.model_copy(update={"grounded_claims": ground_claims(extraction.source_claims)})

    def storyboard(self, lesson: LessonPlan) -> Storyboard:
        return self._parse(Storyboard, STORYBOARD_PROMPT, [{"type": "input_text", "text": lesson.model_dump_json()}])


EXTRACTION_PROMPT = """Analyze an XHS note using its text, images, and popular comments. Output factual source claims, techniques, examples, learner questions, and ranked original video angles. Comments indicate learner interests, never factual evidence. Mark suitable only for IELTS WRITING instruction. Do not translate/reproduce the note as a script."""
LESSON_PROMPT = """Create one original 30-60 second IELTS writing micro-lesson in English. Exactly one learning objective, at most three concepts. IELTS examples must be English. Never promise a band score or teach an unsupported source claim. Prefer a weak/strong example and a retrieval question."""
STORYBOARD_PROMPT = """Compile the lesson into 4-8 semantic scenes totaling 30-60 seconds. Use only title_card, sentence_highlight, reasoning_chain, before_after, quiz, and cta. Narration and on-screen copy are English. Keep mobile text concise; do not specify coordinates. Include one quiz."""


def demo_compile(note: SourceNote) -> tuple[Extraction, LessonPlan, Storyboard]:
    writing_terms = " ".join([note.title, note.description, *note.tags]).lower()
    suitable = any(x in writing_terms for x in ("写作", "作文", "task 2", "writing", "大作文", "小作文"))
    extraction = Extraction(
        suitable=suitable,
        suitability_reason="Contains an IELTS writing signal." if suitable else "No clear IELTS writing lesson signal.",
        source_topic="IELTS writing: developing an argument",
        source_claims=[],
        techniques=["Develop a claim through cause and consequence"],
        examples=[],
        student_questions=[c.content for c in note.comments[:3]],
        potential_video_angles=[VideoAngle(angle="Turn a vague reason into a developed IELTS argument", strength=.82)],
    )
    lesson = LessonPlan(
        learning_objective="Develop a vague IELTS reason using cause and consequence.",
        hook="This vague sentence could weaken your IELTS argument.",
        concept="Connect your claim to a cause and a concrete consequence.",
        weak_example="Public transport is good because it helps cities.",
        strong_example="Investment in public transport reduces reliance on private cars, easing congestion and shortening commute times.",
        retrieval_question="What is missing from the weak sentence?",
    )
    storyboard = Storyboard(duration_target=38, scenes=[
        {"id":"scene_01","type":"title_card","duration":5,"narration":lesson.hook,"title":"Your reason is too vague","subtitle":"Here is how to develop it"},
        {"id":"scene_02","type":"sentence_highlight","duration":7,"narration":"Public transport is good because it helps cities. The phrase helps cities explains almost nothing.","text":lesson.weak_example,"highlight":"helps cities"},
        {"id":"scene_03","type":"reasoning_chain","duration":9,"narration":"Build a logical chain: better public transport means fewer private cars, less congestion, and shorter commutes.","nodes":["Better public transport","Fewer private cars","Less congestion","Shorter commutes"]},
        {"id":"scene_04","type":"before_after","duration":9,"narration":"Now compare the vague claim with a precise, developed argument.","before":lesson.weak_example,"after":lesson.strong_example},
        {"id":"scene_05","type":"quiz","duration":5,"narration":"Quick check. What is missing from the weak sentence?","question":lesson.retrieval_question,"answers":["A clear consequence","A conclusion","A memorised phrase"],"correct_index":0},
        {"id":"scene_06","type":"cta","duration":3,"narration":"Save this and develop one reason today.","title":"Claim → Cause → Consequence","subtitle":"Practise it in your next paragraph"},
    ])
    return extraction, lesson, storyboard


def ai_available() -> bool:
    return bool(os.getenv("OPENAI_API_KEY"))
