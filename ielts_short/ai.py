from __future__ import annotations

import base64
import copy
import json
import os
import re
from pathlib import Path
from typing import Optional, Type, TypeVar

from openai import OpenAI
from pydantic import BaseModel

from .costs import llm_call_cost
from .knowledge import ground_claims
from .models import Extraction, FixCategory, HookVariant, LessonPlan, SourceNote, Storyboard, VideoAngle

T = TypeVar("T", bound=BaseModel)


class AICompiler:
    def __init__(self, model: str = "gpt-5-mini", api_key: Optional[str] = None):
        """``api_key`` is the resolved key itself — see ``OpenAIConfig.resolve_api_key``."""
        self.client = OpenAI(api_key=api_key)
        self.model = model
        # Priced calls since the last drain_usage(); the caller attributes them.
        self.usage_log: list[dict] = []

    def _parse(self, schema: Type[T], instructions: str, content: list[dict],
               operation: str = "unknown") -> T:
        response = self.client.responses.parse(
            model=self.model,
            instructions=instructions,
            input=[{"role": "user", "content": content}],
            text_format=schema,
        )
        # Record before the guard below: an unparseable response was still billed.
        self.usage_log.append(llm_call_cost(self.model, getattr(response, "usage", None), operation))
        if response.output_parsed is None:
            raise RuntimeError("Model returned no structured output")
        return response.output_parsed

    def drain_usage(self) -> list[dict]:
        """Hand back every priced call since the last drain, and reset."""
        records, self.usage_log = self.usage_log, []
        return records

    def extract(self, note: SourceNote) -> Extraction:
        payload = note.model_dump(exclude={"image_paths"})
        content = [{"type": "input_text", "text": json.dumps(payload, ensure_ascii=False)}]
        for image_path in note.image_paths[:8]:
            path = Path(image_path)
            mime = "image/png" if path.suffix.lower() == ".png" else "image/webp"
            content.append({"type": "input_image", "image_url": f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"})
        return self._parse(Extraction, EXTRACTION_PROMPT, content, "extract")

    def lesson(self, extraction: Extraction) -> LessonPlan:
        lesson = self._parse(LessonPlan, LESSON_PROMPT,
                             [{"type": "input_text", "text": extraction.model_dump_json()}], "lesson")
        lesson = lesson.model_copy(update={"grounded_claims": ground_claims(extraction.source_claims)})
        if len(lesson.hook_variants) < 3:
            lesson = lesson.model_copy(update={"hook_variants": self.hooks(lesson)})
        return lesson

    def hooks(self, lesson: LessonPlan) -> list[HookVariant]:
        parsed = self._parse(HookVariantSet, HOOKS_PROMPT, [{"type": "input_text", "text": lesson.model_dump_json(exclude={"hook_variants"})}], "hooks")
        return parsed.variants[:3]

    def storyboard(self, lesson: LessonPlan, strategy: str = "single_fix_deep") -> Storyboard:
        instructions = STORYBOARD_PROMPT + f"\nRequired structural strategy: {strategy}."
        return self._parse(Storyboard, instructions, [{"type": "input_text", "text": lesson.model_dump_json()}], "storyboard")


class HookVariantSet(BaseModel):
    variants: list[HookVariant]


EXTRACTION_PROMPT = """Analyze an XHS note using its text, images, and popular comments. Output factual source claims, techniques, examples, learner questions, and ranked original video angles. Comments indicate learner interests, never factual evidence. Mark suitable only for IELTS WRITING instruction. Do not translate/reproduce the note as a script."""
LESSON_PROMPT = """Create one original 20-28 second IELTS writing micro-lesson in English. Exactly one learning objective, one concept. IELTS examples must be English. Never promise a band score or teach an unsupported source claim. The weak_example must be a realistic 1-3 sentence student paragraph that contains the target error; the strong_example is its Band 7 rewrite. Also provide hook_variants: exactly three, one per archetype (direct_value, curiosity_gap, contrarian), each narration at most 12 words, each onscreen_hook at most 8 words."""

HOOKS_PROMPT = """Write exactly three spoken hooks for this IELTS writing micro-lesson, one per archetype:
- direct_value: state the concrete payoff immediately (e.g. "This one edit takes this sentence from Band 6 to Band 7.").
- curiosity_gap: open an unresolved question about this exact sentence (e.g. "The examiner stopped trusting this essay at word four. Here's why.").
- contrarian: overturn a common belief (e.g. "Your grammar isn't the problem. This vague example is.").
Rules: narration at most 12 words, complete in under 2.5 seconds of speech; onscreen_hook at most 8 words; refer to the lesson's actual weak example; never guarantee a band score."""

STORYBOARD_PROMPT = """Compile the lesson into exactly this scene grammar, in order: hook_payoff, essay_annotate, one or two fix_reveal scenes, summary_payoff, cta_loop. Planned total 18-28 seconds; every scene 0.8-7 seconds.

The video imitates an essay-marking product: a short student example with colored numbered underlines and examiner notes. Examples must be short and focused: the weak example is ONE student sentence of at most 14 words; the Band 7 rewrite is one sentence of at most 22 words. The narration must read each example aloud verbatim when it appears.
- hook_payoff: paragraph = the weak sentence (visible from frame 0), strikethrough_text = the weak fragment, corrected_text = the Band 7 rewrite. Narration = the direct_value hook variant, at most 12 words. Duration at most 3 seconds. The payoff is shown before it is explained.
- essay_annotate: paragraph = the weak sentence; annotations = 1-3 spans whose text is an EXACT substring of the paragraph, each with a category (grammar, cohesion, vocabulary, task_response). Narration = "Weak example: " followed by the weak sentence verbatim. Include open_loop: one short on-screen tease about the fix.
- fix_reveal: original = the exact weak fragment, corrected = the Band 7 wording, explanation at most 14 words, optional also_accepted alternative.
- summary_payoff: before = weak sentence, after = Band 7 rewrite. Narration = "Now the Band 7 version: " followed by the rewrite verbatim.
- cta_loop narration must be exactly: 'Follow for daily tips. Practice free at DearKiwi.com.' Duration at most 3 seconds.

Total narration across all scenes at most 78 words. Never guarantee a band score. Narration and on-screen copy are English. Keep on-screen text concise; do not specify coordinates."""


DEMO_LESSONS = [
    {
        "topic":"Developing an argument", "objective":"Develop a vague IELTS reason using cause and consequence.",
        "hook":"This vague sentence could weaken your IELTS argument.", "concept":"Connect your claim to a cause and a concrete consequence.",
        "weak":"Public transport is good because it helps cities.",
        "strong":"Investment in public transport reduces reliance on private cars, easing congestion and shortening commute times.",
        "hook_question":"Why does this sentence feel weak?",
        "chain":["Better public transport","Fewer private cars","Less congestion","Shorter commutes"],
        "question":"What is missing from the weak sentence?", "answers":["A clear consequence","A conclusion","A memorised phrase"]
    },
    {
        "topic":"Writing a clear thesis", "objective":"Write a thesis that answers the question and states a clear position.",
        "hook":"A vague thesis makes your whole essay harder to follow.", "concept":"Answer the task directly, then state your position in one precise sentence.",
        "weak":"This essay will discuss both views about working from home.",
        "strong":"Although remote work can reduce collaboration, I believe its flexibility and time savings make it beneficial overall.",
        "hook_question":"Can you find the writer’s opinion?",
        "chain":["Identify both views","Choose a position","Give two reasons","Write one sentence"],
        "question":"What must a strong thesis include?", "answers":["A clear position","A memorised hook","Every example"]
    },
    {
        "topic":"Using specific examples", "objective":"Replace a general statement with a relevant, specific IELTS example.",
        "hook":"Your example may be too general to support your idea.", "concept":"Name a realistic group, action, and result instead of saying something helps everyone.",
        "weak":"Technology helps students learn better.",
        "strong":"Recorded university lectures let students replay difficult explanations, helping them review concepts at their own pace.",
        "hook_question":"Is this example specific enough?",
        "chain":["Choose a group","Name the action","Show the result","Link to the claim"],
        "question":"Which detail makes an example specific?", "answers":["A concrete action","A long introduction","An idiom"]
    },
    {
        "topic":"Improving paragraph cohesion", "objective":"Connect sentences logically without overusing basic linking words.",
        "hook":"Using furthermore everywhere does not create real cohesion.", "concept":"Repeat the key idea naturally and show the logical relationship between sentences.",
        "weak":"Furthermore, cars cause traffic. Furthermore, they create pollution.",
        "strong":"Heavy car use not only increases congestion but also worsens urban air quality through exhaust emissions.",
        "hook_question":"Do these ideas really connect?",
        "chain":["Keep one topic","Show the relationship","Use precise reference","Remove repetition"],
        "question":"What creates cohesion?", "answers":["A clear logical link","More connectors","Longer sentences"]
    },
    {
        "topic":"Writing a focused conclusion", "objective":"Write a concise conclusion that restates the position without adding new ideas.",
        "hook":"Do not introduce a brand-new argument in your conclusion.", "concept":"Restate your position and summarise the main reasons using fresh wording.",
        "weak":"In conclusion, this issue has many advantages and disadvantages.",
        "strong":"In conclusion, cities should prioritise public transport because it reduces congestion and improves access to work.",
        "hook_question":"What’s wrong with this conclusion?",
        "chain":["Return to the question","Restate your position","Summarise reasons","Add no new idea"],
        "question":"What should a conclusion avoid?", "answers":["A new argument","A clear position","A short summary"]
    },
    {
        "topic":"Writing focused topic sentences", "objective":"Write a topic sentence that states one clear paragraph idea.",
        "hook":"A paragraph becomes confusing when its topic sentence contains two competing ideas.",
        "concept":"Choose one controlling idea and make every supporting sentence develop it.",
        "weak":"There are many issues with cities, and public transport is also important.",
        "strong":"Reliable public transport improves access to employment for low-income urban residents.",
        "hook_question":"Is this paragraph trying too much?",
        "chain":["Choose one main idea","State it directly","Remove extra topics","Develop that idea"],
        "question":"What controls a focused paragraph?", "answers":["One central idea","Several broad topics","A rhetorical question"]
    },
    {
        "topic":"Using cautious academic language", "objective":"Qualify a broad claim so it becomes accurate and defensible.",
        "hook":"Words like always and everyone can make an IELTS claim impossible to defend.",
        "concept":"Use cautious language such as can, often, or in many cases when exceptions exist.",
        "weak":"Online education always gives every student better results.",
        "strong":"Online education can improve outcomes for students who need flexible access to lessons.",
        "hook_question":"Is this claim too strong?",
        "chain":["Find the absolute claim","Check for exceptions","Add a qualifier","Keep the position clear"],
        "question":"Which word makes a claim more cautious?", "answers":["Can","Always","Every"]
    },
    {
        "topic":"Answering every part of the task", "objective":"Plan one clear response for each part of a two-part IELTS question.",
        "hook":"A well-written essay can still lose Task Response marks if it answers only half the question.",
        "concept":"Underline each instruction, assign one main idea to each, and check both in the conclusion.",
        "weak":"This essay explains why people move to cities but ignores whether this is positive.",
        "strong":"People move to cities for employment, and this trend is largely positive because it expands access to services.",
        "hook_question":"Did you answer the whole question?",
        "chain":["Underline both questions","Plan one answer each","Develop both answers","Check the conclusion"],
        "question":"What should you do with a two-part task?", "answers":["Answer both parts","Choose one part","Combine them vaguely"]
    },
    {
        "topic":"Explaining evidence", "objective":"Explain how an example supports the paragraph’s main claim.",
        "hook":"An example alone does not finish your argument.", "concept":"After an example, add one sentence explaining why the result supports your main idea.",
        "weak":"For example, many companies allow remote work.",
        "strong":"For example, many companies allow remote work, which reduces commuting time and gives employees more time for family responsibilities.",
        "hook_question":"Could one missing link lower your score?",
        "chain":["State the claim","Give an example","Explain the result","Link it back"],
        "question":"What should follow an example?", "answers":["A link to the claim","A new topic","Another introduction"]
    },
    {
        "topic":"Using precise references", "objective":"Replace an unclear pronoun with a precise reference to the intended idea.",
        "hook":"Vague words such as this and it can hide your logic.", "concept":"Name the exact action or result when a pronoun could refer to more than one idea.",
        "weak":"Cities build more roads, but this does not solve it.",
        "strong":"Building additional roads does not solve long-term congestion because it can encourage more people to drive.",
        "hook_question":"What do stronger IELTS essays name clearly?",
        "chain":["Find the vague pronoun","Identify its meaning","Name the exact idea","Check the logic"],
        "question":"When is a pronoun unclear?", "answers":["When it has several possible meanings","When it is short","When it begins a sentence"]
    },
    {
        "topic":"Choosing formal vocabulary", "objective":"Replace informal wording with clear, natural academic vocabulary.",
        "hook":"Informal words can make a strong idea sound imprecise.", "concept":"Replace conversational words with precise alternatives, without forcing rare or unnatural vocabulary.",
        "weak":"A lot of kids get bad results because schools do not have enough stuff.",
        "strong":"Many students achieve poor results because their schools lack essential learning resources.",
        "hook_question":"Before Band 7, fix informal vocabulary.",
        "chain":["Find casual wording","Identify the exact meaning","Choose a natural alternative","Keep the sentence clear"],
        "question":"What makes vocabulary effective?", "answers":["Precision and natural use","The longest possible word","Memorised expressions"]
    },
    {
        "topic":"Removing redundant wording", "objective":"Make an IELTS sentence more concise by removing repeated meaning.",
        "hook":"Repeated meaning can weaken an otherwise clear sentence.", "concept":"Keep the strongest expression and delete words that repeat the same idea.",
        "weak":"This policy is essential and necessary for future planning ahead.",
        "strong":"This policy is essential for future planning.",
        "hook_question":"Could repeated words lower your score?",
        "chain":["Find repeated meaning","Keep the precise phrase","Delete the duplication","Read for clarity"],
        "question":"What should concise writing remove?", "answers":["Repeated meaning","Specific evidence","Clear reasoning"]
    },
    {
        "topic":"Using concession", "objective":"Acknowledge an opposing point without weakening the main position.",
        "hook":"A balanced argument can still express a decisive position.", "concept":"Use although to recognize a valid limitation, then make your main judgment clear.",
        "weak":"Public transport is expensive. It is always the best solution.",
        "strong":"Although public transport requires substantial investment, it remains an effective long-term solution to urban congestion.",
        "hook_question":"What do balanced Band 7 arguments include?",
        "chain":["Identify a limitation","Acknowledge it briefly","State your judgment","Support the position"],
        "question":"What does concession demonstrate?", "answers":["Balanced evaluation","An uncertain opinion","A new topic"]
    },
    {
        "topic":"Fixing comma splices", "objective":"Correctly join two complete ideas instead of separating them with only a comma.",
        "hook":"One small punctuation error can blur a strong argument.", "concept":"Join complete clauses with a conjunction or semicolon, or separate them into two sentences.",
        "weak":"Online learning is flexible, it can also feel isolating.",
        "strong":"Online learning is flexible, but it can also feel isolating.",
        "hook_question":"Before your test, fix this punctuation mistake.",
        "chain":["Find both complete clauses","Choose their relationship","Add a conjunction","Check the punctuation"],
        "question":"Can a comma join two clauses alone?", "answers":["No","Always","Only in conclusions"]
    },
    {
        "topic":"Varying sentence openings", "objective":"Improve paragraph flow by avoiding the same sentence opening repeatedly.",
        "hook":"Repeated sentence openings can make good ideas sound mechanical.", "concept":"Vary how sentences begin while keeping the logical subject and relationship clear.",
        "weak":"Governments should fund buses. Governments should improve routes. Governments should reduce fares.",
        "strong":"Governments should fund reliable buses. By improving routes and reducing fares, they can make public transport accessible to more residents.",
        "hook_question":"Does your paragraph sound too repetitive?",
        "chain":["Spot repeated openings","Combine related ideas","Vary the structure","Preserve clear meaning"],
        "question":"Why vary sentence openings?", "answers":["To improve flow","To hide the subject","To make every sentence longer"]
    },
]


CRITERION_CATEGORIES = {
    "task response": "task_response",
    "coherence": "cohesion",
    "cohesion": "cohesion",
    "lexical": "vocabulary",
    "vocabulary": "vocabulary",
    "grammar": "grammar",
    "grammatical": "grammar",
    "punctuation": "grammar",
}

CATEGORY_LABELS = {
    "grammar": "grammar",
    "cohesion": "cohesion",
    "vocabulary": "vocabulary",
    "task_response": "task response",
}


def category_for(text: str) -> FixCategory:
    lowered = (text or "").lower()
    for keyword, category in CRITERION_CATEGORIES.items():
        if keyword in lowered:
            return category
    return "task_response"


def build_hook_variants(category: FixCategory) -> list[HookVariant]:
    # The contrarian hook dismisses a *different* skill than the one being fixed.
    foil = "grammar" if category != "grammar" else "vocabulary"
    return [
        HookVariant(
            archetype="direct_value",
            narration="This one edit takes this sentence from Band 6 to Band 7.",
            onscreen_hook="One edit: Band 6 → 7",
        ),
        HookVariant(
            archetype="curiosity_gap",
            narration="An examiner marked this sentence down. The reason surprises most students.",
            onscreen_hook="Why did this lose marks?",
        ),
        HookVariant(
            archetype="contrarian",
            narration=f"Your {foil} isn't the problem. This sentence is.",
            onscreen_hook=f"It's not your {foil}",
        ),
    ]


CTA_NARRATION = "Follow for daily tips. Practice free at DearKiwi.com."


def _focus_example(text: str, max_words: int) -> str:
    """One short, focused example sentence — on screen and read aloud verbatim."""
    text = re.sub(r"\s+", " ", str(text)).strip()
    # Curated records sometimes describe prompt+response; keep only the response clause.
    match = re.search(r"Response:\s*(.+)", text)
    if match:
        text = match.group(1).strip()
    text = re.sub(r"^(?:Prompt|Response|Example)\s*:\s*", "", text)
    words = text.split()
    if len(words) > max_words:
        kept = words[:max_words]
        # Prefer ending on a clause boundary so the spoken example sounds complete.
        comma_positions = [i for i, word in enumerate(kept) if word.endswith((",", ";"))]
        if comma_positions and comma_positions[-1] >= max_words // 2:
            kept = kept[: comma_positions[-1] + 1]
        else:
            stopwords = {"the", "a", "an", "of", "to", "and", "or", "but", "which",
                         "that", "is", "are", "with", "for", "in", "on", "their"}
            while kept and kept[-1].lower().strip(",;:.") in stopwords:
                kept.pop()
        text = " ".join(kept).rstrip(" ,;:.") + "."
    if text and text[0].islower():
        text = text[0].upper() + text[1:]
    return text


def build_annotation_storyboard(weak: str, strong: str, category: FixCategory,
                                explanation: str, also_accepted: Optional[str],
                                hook_variants: list[HookVariant]) -> Storyboard:
    """One deterministic annotation-UI storyboard: hook payoff → annotate → fix → payoff → CTA.

    The examples stay short and focused, and the narration reads them aloud verbatim.
    """
    weak = _focus_example(weak, 14)
    strong = _focus_example(strong, 22)
    direct = next((v for v in hook_variants if v.archetype == "direct_value"), hook_variants[0])
    open_loop = "The fix is the one most students never see coming."
    label = CATEGORY_LABELS[category]
    return Storyboard(duration_target=22, scenes=[
        {"id": "scene_01", "type": "hook_payoff", "duration": 2.5,
         "narration": direct.narration, "paragraph": weak, "strikethrough_text": weak,
         "corrected_text": strong, "onscreen_hook": direct.onscreen_hook,
         "archetype": direct.archetype},
        {"id": "scene_02", "type": "essay_annotate", "duration": 5,
         "narration": f"Weak example: {weak}",
         "paragraph": weak,
         "annotations": [{"index": 1, "text": weak, "category": category}],
         "focus_index": 1, "open_loop": open_loop},
        {"id": "scene_03", "type": "fix_reveal", "duration": 6,
         "narration": f"The {label} fix: {_focus_example(explanation, 12)}",
         "annotation_index": 1, "category": category, "original": weak,
         "corrected": strong, "explanation": _focus_example(explanation, 14),
         "also_accepted": _mobile_text(also_accepted, 120) if also_accepted else None},
        {"id": "scene_04", "type": "summary_payoff", "duration": 5.5,
         "narration": f"Now the Band 7 version: {strong}",
         "before": weak, "after": strong},
        {"id": "scene_05", "type": "cta_loop", "duration": 3,
         "narration": CTA_NARRATION, "title": "Practice this tip free", "subtitle": "DearKiwi.com"},
    ])


def demo_compile(note: SourceNote, variant: int = 0) -> tuple[Extraction, LessonPlan, Storyboard]:
    if note.curated_content:
        return compile_curated_tip(note, variant)
    writing_terms = " ".join([note.title, note.description, *note.tags]).lower()
    suitable = any(x in writing_terms for x in ("写作", "作文", "task 2", "writing", "大作文", "小作文"))
    title_tags = " ".join([note.title, *note.tags]).lower()
    if any(x in title_tags for x in ("口语", "阅读", "speaking", "reading")):
        suitable = False
    spec = DEMO_LESSONS[variant % len(DEMO_LESSONS)]
    category = category_for(spec["topic"] + " " + spec["concept"])
    hook_variants = build_hook_variants(category)
    weak = _focus_example(spec["weak"], 14)
    strong = _focus_example(spec["strong"], 22)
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
        learning_objective=spec["objective"], hook=hook_variants[0].narration, concept=spec["concept"],
        weak_example=weak, strong_example=strong, retrieval_question=spec["question"],
        hook_variants=hook_variants,
    )
    storyboard = build_annotation_storyboard(
        weak=weak, strong=strong, category=category,
        explanation=spec["concept"], also_accepted=None, hook_variants=hook_variants,
    )
    return extraction, lesson, storyboard


def _mobile_text(text: str, limit: int = 175) -> str:
    if len(text) <= limit:
        return text
    shortened = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:")
    return shortened + "."


def compile_curated_tip(note: SourceNote, variant: int = 0) -> tuple[Extraction, LessonPlan, Storyboard]:
    """Compile the curated Band 6→7 dataset without replacing it with demo content."""
    data = note.curated_content
    slug = str(data.get("slug") or note.source_id)
    topic = slug.replace("_", " ").title()
    weak = _focus_example(str(data.get("weak_example") or data.get("band6_problem") or ""), 14)
    strong = _focus_example(str(data.get("band7_example") or data.get("band7_target") or ""), 22)
    concept = str(data.get("tip") or "")
    category = category_for(str(data.get("criterion") or "") + " " + topic)
    hook_variants = build_hook_variants(category)
    quick_check = data.get("quick_check") or {}
    also_accepted = str(quick_check.get("explanation") or "") or None
    extraction = Extraction(
        suitable=True,
        suitability_reason="Curated IELTS writing Band 6 to Band 7 lesson.",
        source_topic=f"IELTS writing: {topic}",
        source_claims=[str(data.get("band7_target") or "")],
        techniques=[concept], examples=[weak, strong], student_questions=[],
        potential_video_angles=[VideoAngle(angle=topic, strength=.95)],
    )
    lesson = LessonPlan(
        learning_objective=concept, hook=hook_variants[0].narration, concept=concept,
        weak_example=weak, strong_example=strong,
        retrieval_question=str(data.get("lesson_question") or "How can you improve this?"),
        hook_variants=hook_variants,
    )
    storyboard = build_annotation_storyboard(
        weak=weak, strong=strong, category=category,
        explanation=concept, also_accepted=also_accepted, hook_variants=hook_variants,
    )
    return extraction, lesson, storyboard


def _new_scene_id(scenes: list[dict], base: str) -> str:
    used = {scene["id"] for scene in scenes}
    index, candidate = 2, base
    while candidate in used:
        candidate = f"{base}_{index}"
        index += 1
    return candidate


def _split_fix(scenes: list[dict]) -> None:
    """Split one fix_reveal into a rapid correction card plus a why-it-works card."""
    index = next((i for i, scene in enumerate(scenes) if scene["type"] == "fix_reveal"), None)
    if index is None:
        return
    target = scenes[index]
    fix, why = copy.deepcopy(target), copy.deepcopy(target)
    fix["narration"] = "Strike the weak wording. Here is the Band 7 version."
    fix["also_accepted"] = None
    why["id"] = _new_scene_id(scenes, target["id"] + "_why")
    why["narration"] = _mobile_text(target["explanation"], 120)
    scenes[index:index + 1] = [fix, why]


def _retime_scenes(scenes: list[dict]) -> None:
    """Narration-paced durations, compressed into the 15-30 second contract."""
    for scene in scenes:
        words = len(scene.get("narration", "").split())
        floor = 2.0 if scene["type"] in {"hook_payoff", "cta_loop"} else 2.5
        scene["duration"] = round(max(floor, min(7.0, words / 2.6 + .6)), 3)
    total = sum(scene["duration"] for scene in scenes)
    if total > 28:
        factor = 28 / total
        for scene in scenes:
            scene["duration"] = round(max(.8, scene["duration"] * factor), 3)
    elif total < 15:
        factor = 15.5 / total
        for scene in scenes:
            scene["duration"] = round(min(7.0, scene["duration"] * factor), 3)


def create_storyboard_variant(storyboard: Storyboard, strategy: str) -> Storyboard:
    """Create structural diversity before retention optimization begins."""
    scenes = [scene.model_dump(mode="json") for scene in storyboard.scenes]
    if strategy == "two_fix_rapid":
        _split_fix(scenes)
    elif strategy == "payoff_first_reveal":
        payoff = [scene for scene in scenes if scene["type"] == "summary_payoff"]
        scenes = [scene for scene in scenes if scene["type"] != "summary_payoff"]
        scenes[1:1] = payoff
    # "single_fix_deep" (and unknown strategies) keep the base structure.
    _retime_scenes(scenes)
    return Storyboard(duration_target=min(30, sum(scene["duration"] for scene in scenes)), scenes=scenes)


def ai_available(api_key: Optional[str]) -> bool:
    """True when a usable OpenAI key was resolved from config or the environment."""
    return bool(api_key)
