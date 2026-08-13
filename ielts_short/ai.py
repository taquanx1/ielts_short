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
STORYBOARD_PROMPT = """Compile the lesson into 4-8 semantic scenes totaling 30-60 seconds. Scene 1 must be a title_card with a unique direct question that explicitly points to the exact flaw in the weak example. Scene 2 must immediately show and read that key weak example using sentence_highlight; do not add background or definitions between the question and example. The final CTA narration must be exactly: 'Follow for daily IELTS tips — and practice this tip free at DearKiwi.com'. Use only title_card, sentence_highlight, reasoning_chain, before_after, quiz, and cta. Narration and on-screen copy are English. Keep mobile text concise; do not specify coordinates. Include one quiz."""


DEMO_LESSONS = [
    {
        "topic":"Developing an argument", "objective":"Develop a vague IELTS reason using cause and consequence.",
        "hook":"This vague sentence could weaken your IELTS argument.", "concept":"Connect your claim to a cause and a concrete consequence.",
        "weak":"Public transport is good because it helps cities.",
        "strong":"Investment in public transport reduces reliance on private cars, easing congestion and shortening commute times.",
        "hook_question":"Why does ‘helps cities’ fail to develop this argument?",
        "chain":["Better public transport","Fewer private cars","Less congestion","Shorter commutes"],
        "question":"What is missing from the weak sentence?", "answers":["A clear consequence","A conclusion","A memorised phrase"]
    },
    {
        "topic":"Writing a clear thesis", "objective":"Write a thesis that answers the question and states a clear position.",
        "hook":"A vague thesis makes your whole essay harder to follow.", "concept":"Answer the task directly, then state your position in one precise sentence.",
        "weak":"This essay will discuss both views about working from home.",
        "strong":"Although remote work can reduce collaboration, I believe its flexibility and time savings make it beneficial overall.",
        "hook_question":"What position does this thesis actually take?",
        "chain":["Identify both views","Choose a position","Give two reasons","Write one sentence"],
        "question":"What must a strong thesis include?", "answers":["A clear position","A memorised hook","Every example"]
    },
    {
        "topic":"Using specific examples", "objective":"Replace a general statement with a relevant, specific IELTS example.",
        "hook":"Your example may be too general to support your idea.", "concept":"Name a realistic group, action, and result instead of saying something helps everyone.",
        "weak":"Technology helps students learn better.",
        "strong":"Recorded university lectures let students replay difficult explanations, helping them review concepts at their own pace.",
        "hook_question":"Why is ‘helps students’ not a specific example?",
        "chain":["Choose a group","Name the action","Show the result","Link to the claim"],
        "question":"Which detail makes an example specific?", "answers":["A concrete action","A long introduction","An idiom"]
    },
    {
        "topic":"Improving paragraph cohesion", "objective":"Connect sentences logically without overusing basic linking words.",
        "hook":"Using furthermore everywhere does not create real cohesion.", "concept":"Repeat the key idea naturally and show the logical relationship between sentences.",
        "weak":"Furthermore, cars cause traffic. Furthermore, they create pollution.",
        "strong":"Heavy car use not only increases congestion but also worsens urban air quality through exhaust emissions.",
        "hook_question":"Do these two ‘furthermore’ sentences really connect?",
        "chain":["Keep one topic","Show the relationship","Use precise reference","Remove repetition"],
        "question":"What creates cohesion?", "answers":["A clear logical link","More connectors","Longer sentences"]
    },
    {
        "topic":"Writing a focused conclusion", "objective":"Write a concise conclusion that restates the position without adding new ideas.",
        "hook":"Do not introduce a brand-new argument in your conclusion.", "concept":"Restate your position and summarise the main reasons using fresh wording.",
        "weak":"In conclusion, this issue has many advantages and disadvantages.",
        "strong":"In conclusion, cities should prioritise public transport because it reduces congestion and improves access to work.",
        "hook_question":"What clear position does this conclusion give?",
        "chain":["Return to the question","Restate your position","Summarise reasons","Add no new idea"],
        "question":"What should a conclusion avoid?", "answers":["A new argument","A clear position","A short summary"]
    },
    {
        "topic":"Writing focused topic sentences", "objective":"Write a topic sentence that states one clear paragraph idea.",
        "hook":"A paragraph becomes confusing when its topic sentence contains two competing ideas.",
        "concept":"Choose one controlling idea and make every supporting sentence develop it.",
        "weak":"There are many issues with cities, and public transport is also important.",
        "strong":"Reliable public transport improves access to employment for low-income urban residents.",
        "hook_question":"How many ideas are competing in this topic sentence?",
        "chain":["Choose one main idea","State it directly","Remove extra topics","Develop that idea"],
        "question":"What controls a focused paragraph?", "answers":["One central idea","Several broad topics","A rhetorical question"]
    },
    {
        "topic":"Using cautious academic language", "objective":"Qualify a broad claim so it becomes accurate and defensible.",
        "hook":"Words like always and everyone can make an IELTS claim impossible to defend.",
        "concept":"Use cautious language such as can, often, or in many cases when exceptions exist.",
        "weak":"Online education always gives every student better results.",
        "strong":"Online education can improve outcomes for students who need flexible access to lessons.",
        "hook_question":"Can ‘always’ and ‘every student’ really be defended?",
        "chain":["Find the absolute claim","Check for exceptions","Add a qualifier","Keep the position clear"],
        "question":"Which word makes a claim more cautious?", "answers":["Can","Always","Every"]
    },
    {
        "topic":"Answering every part of the task", "objective":"Plan one clear response for each part of a two-part IELTS question.",
        "hook":"A well-written essay can still lose Task Response marks if it answers only half the question.",
        "concept":"Underline each instruction, assign one main idea to each, and check both in the conclusion.",
        "weak":"This essay explains why people move to cities but ignores whether this is positive.",
        "strong":"People move to cities for employment, and this trend is largely positive because it expands access to services.",
        "hook_question":"Which half of this two-part task is missing?",
        "chain":["Underline both questions","Plan one answer each","Develop both answers","Check the conclusion"],
        "question":"What should you do with a two-part task?", "answers":["Answer both parts","Choose one part","Combine them vaguely"]
    },
]


def demo_compile(note: SourceNote, variant: int = 0) -> tuple[Extraction, LessonPlan, Storyboard]:
    writing_terms = " ".join([note.title, note.description, *note.tags]).lower()
    suitable = any(x in writing_terms for x in ("写作", "作文", "task 2", "writing", "大作文", "小作文"))
    title_tags = " ".join([note.title, *note.tags]).lower()
    if any(x in title_tags for x in ("口语", "阅读", "speaking", "reading")):
        suitable = False
    spec = DEMO_LESSONS[variant % len(DEMO_LESSONS)]
    extraction = Extraction(
        suitable=suitable,
        suitability_reason="Contains an IELTS writing signal." if suitable else "No clear IELTS writing lesson signal.",
        source_topic=f"IELTS writing: {spec['topic']}",
        source_claims=[],
        techniques=[spec["concept"]],
        examples=[],
        student_questions=[c.content for c in note.comments[:3]],
        potential_video_angles=[VideoAngle(angle=spec["topic"], strength=.82)],
    )
    lesson = LessonPlan(
        learning_objective=spec["objective"], hook=spec["hook"], concept=spec["concept"],
        weak_example=spec["weak"], strong_example=spec["strong"], retrieval_question=spec["question"],
    )
    storyboard = Storyboard(duration_target=38, scenes=[
        {"id":"scene_01","type":"title_card","duration":2,"narration":spec["hook_question"],"title":spec["hook_question"],"subtitle":spec["topic"]},
        {"id":"scene_02","type":"sentence_highlight","duration":7,"narration":f"Weak example: {lesson.weak_example} The key idea is unclear.","text":lesson.weak_example,"highlight":"too vague or repetitive"},
        {"id":"scene_03","type":"reasoning_chain","duration":10,"narration":f"Follow four steps: {spec['chain'][0]}; {spec['chain'][1]}; {spec['chain'][2]}; and {spec['chain'][3]}.","nodes":spec["chain"]},
        {"id":"scene_04","type":"before_after","duration":11,"narration":f"Now the improved example: {lesson.strong_example} This version makes the support explicit.","before":lesson.weak_example,"after":lesson.strong_example},
        {"id":"scene_05","type":"quiz","duration":7,"narration":f"{lesson.retrieval_question} The correct answer is {spec['answers'][0]}.","question":lesson.retrieval_question,"answers":spec["answers"],"correct_index":0},
        {"id":"scene_06","type":"cta","duration":7,"narration":"Follow for daily IELTS tips — and practice this tip free at DearKiwi.com","title":"Practice this tip free","subtitle":"DearKiwi.com"},
    ])
    return extraction, lesson, storyboard


def ai_available() -> bool:
    return bool(os.getenv("OPENAI_API_KEY"))
