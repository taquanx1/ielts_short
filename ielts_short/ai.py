from __future__ import annotations

import base64
import copy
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
    def __init__(self, model: str = "gpt-5-mini", api_key_env: str = "OPENAI_API_KEY"):
        self.client = OpenAI(api_key=os.getenv(api_key_env))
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

    def storyboard(self, lesson: LessonPlan, strategy: str = "progressive_reveal") -> Storyboard:
        instructions = STORYBOARD_PROMPT + f"\nRequired structural strategy: {strategy}."
        return self._parse(Storyboard, instructions, [{"type": "input_text", "text": lesson.model_dump_json()}])


EXTRACTION_PROMPT = """Analyze an XHS note using its text, images, and popular comments. Output factual source claims, techniques, examples, learner questions, and ranked original video angles. Comments indicate learner interests, never factual evidence. Mark suitable only for IELTS WRITING instruction. Do not translate/reproduce the note as a script."""
LESSON_PROMPT = """Create one original 30-60 second IELTS writing micro-lesson in English. Exactly one learning objective, at most three concepts. IELTS examples must be English. Never promise a band score or teach an unsupported source claim. Prefer a weak/strong example and a retrieval question."""
HOOK_IDEA_SEEDS = [
    "Want a Band 7 in IELTS Writing? Don’t miss this tip.",
    "If you’re aiming for Band 7+, stop making this writing mistake.",
    "This one IELTS Writing trick could push you closer to Band 7.",
    "Still stuck at Band 6.5? This might be why.",
    "Want to turn your IELTS Writing from Band 6 to Band 7? Watch this.",
    "Most IELTS candidates lose marks here without realizing it.",
    "Before your next IELTS Writing test, you need to know this.",
    "If Band 7 is your goal, never do this in IELTS Writing.",
    "Your IELTS Writing score may be lower because of this one mistake.",
    "Here’s what Band 7 IELTS essays do differently.",
]

STORYBOARD_PROMPT = """Compile the lesson into 6-12 short semantic scenes with a planned total of 20-60 seconds. Prefer 1-5 second scenes and introduce only one new piece of information per scene. Vary structure rather than always using hook → problem → reasoning → comparison. Scene 1 must contain a new, short, eye-catching hook inspired by one of the hook idea seeds below. Preserve the seed's curiosity and Band 7 aspiration, but rewrite it for this lesson; do not copy a seed verbatim and do not guarantee a score. Show the weak example or concrete problem within the first two scenes. Use progressive reveals, short reasoning chunks, early payoff previews, or clause-by-clause example builds according to the required strategy. Do not create a quiz, retrieval-question, or QUICK CHECK scene. The final CTA narration must be exactly: 'Follow for daily IELTS tips — and practice this tip free at DearKiwi.com'. Use only title_card, sentence_highlight, reasoning_chain, before_after, and cta. Scene types may repeat. Narration and on-screen copy are English. Keep mobile text concise; do not specify coordinates.

Hook idea seeds:
""" + "\n".join(f"- {seed}" for seed in HOOK_IDEA_SEEDS)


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


DEMO_HOOKS = [
    "Want Band 7? Build stronger arguments.",
    "Aiming for Band 7+? Fix your thesis.",
    "Could specific examples lift your writing?",
    "Still at Band 6.5? Check your cohesion.",
    "Want Band 7? Sharpen your conclusion.",
    "Many candidates lose marks in topic sentences.",
    "Before test day, soften absolute claims.",
    "Band 7 goal? Answer every task part.",
    "Could one vague claim lower your score?",
    "What do stronger IELTS essays do differently?",
    "Before Band 7, fix informal vocabulary.",
    "Could repeated words lower your score?",
    "What do balanced Band 7 arguments include?",
    "Before your test, fix this punctuation mistake.",
    "Does your paragraph sound too repetitive?",
]


def demo_compile(note: SourceNote, variant: int = 0) -> tuple[Extraction, LessonPlan, Storyboard]:
    if note.curated_content:
        return compile_curated_tip(note, variant)
    writing_terms = " ".join([note.title, note.description, *note.tags]).lower()
    suitable = any(x in writing_terms for x in ("写作", "作文", "task 2", "writing", "大作文", "小作文"))
    title_tags = " ".join([note.title, *note.tags]).lower()
    if any(x in title_tags for x in ("口语", "阅读", "speaking", "reading")):
        suitable = False
    spec = DEMO_LESSONS[variant % len(DEMO_LESSONS)]
    hook = DEMO_HOOKS[variant % len(DEMO_HOOKS)]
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
        {"id":"scene_01","type":"title_card","duration":2,"narration":hook,"title":hook,"subtitle":spec["topic"]},
        {"id":"scene_02","type":"sentence_highlight","duration":7,"narration":f"Weak example: {lesson.weak_example} The key idea is unclear.","text":lesson.weak_example,"highlight":"too vague or repetitive"},
        {"id":"scene_03","type":"reasoning_chain","duration":10,"narration":f"Follow four steps: {spec['chain'][0]}; {spec['chain'][1]}; {spec['chain'][2]}; and {spec['chain'][3]}.","nodes":spec["chain"]},
        {"id":"scene_04","type":"before_after","duration":11,"narration":f"Now the improved example: {lesson.strong_example} This version makes the support explicit.","before":lesson.weak_example,"after":lesson.strong_example},
        {"id":"scene_05","type":"cta","duration":7,"narration":"Follow for daily IELTS tips — and practice this tip free at DearKiwi.com","title":"Practice this tip free","subtitle":"DearKiwi.com"},
    ])
    return extraction, lesson, storyboard


CURATED_HOOKS = {
    "answer_every_part_of_the_prompt": "Want Band 7? Answer every task part.",
    "state_a_clear_position_early": "Aiming for Band 7+? State your position.",
    "develop_the_logic_chain": "Still at Band 6.5? Develop your logic.",
    "use_specific_examples": "Band 7 essays use specific evidence.",
    "fewer_ideas_more_depth": "Want Band 7? Develop fewer ideas deeply.",
}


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
    method = [str(step) for step in data.get("micro_method") or []][:4]
    while len(method) < 2:
        method.append(str(data.get("tip") or "Apply the improvement clearly."))
    weak = _mobile_text(str(data.get("weak_example") or data.get("band6_problem") or ""))
    strong = _mobile_text(str(data.get("band7_example") or data.get("band7_target") or ""))
    hook = CURATED_HOOKS.get(slug, str(data.get("lesson_question") or "Want stronger IELTS writing?"))
    concept = str(data.get("tip") or "")
    extraction = Extraction(
        suitable=True,
        suitability_reason="Curated IELTS writing Band 6 to Band 7 lesson.",
        source_topic=f"IELTS writing: {topic}",
        source_claims=[str(data.get("band7_target") or "")],
        techniques=[concept], examples=[weak, strong], student_questions=[],
        potential_video_angles=[VideoAngle(angle=topic, strength=.95)],
    )
    lesson = LessonPlan(
        learning_objective=concept, hook=hook, concept=concept,
        weak_example=weak, strong_example=strong,
        retrieval_question=str(data.get("lesson_question") or "How can you improve this?"),
    )
    storyboard = Storyboard(duration_target=37, scenes=[
        {"id":"scene_01","type":"title_card","duration":2,"narration":hook,"title":hook,"subtitle":str(data.get("criterion") or "IELTS Writing")},
        {"id":"scene_02","type":"sentence_highlight","duration":7,"narration":f"Here is the Band 6 problem: {weak}","text":weak,"highlight":_mobile_text(str(data.get("band6_problem") or "Needs clearer development"), 80)},
        {"id":"scene_03","type":"reasoning_chain","duration":10,"narration":"Use these steps: " + "; ".join(method) + ".","nodes":method},
        {"id":"scene_04","type":"before_after","duration":11,"narration":f"Now compare the Band 7 version: {strong}","before":weak,"after":strong},
        {"id":"scene_05","type":"cta","duration":7,"narration":"Follow for daily IELTS tips — and practice this tip free at DearKiwi.com","title":"Practice this tip free","subtitle":"DearKiwi.com"},
    ])
    return extraction, lesson, storyboard


def _split_narration(text: str) -> tuple[str, str]:
    words = text.split()
    midpoint = max(1, len(words) // 2)
    first = " ".join(words[:midpoint]).rstrip(" ,;:") + "."
    second = " ".join(words[midpoint:]).strip()
    return first, second or "Continue with the next step."


def _new_scene_id(scenes: list[dict], base: str) -> str:
    used = {scene["id"] for scene in scenes}
    index, candidate = 2, base
    while candidate in used:
        candidate = f"{base}_{index}"
        index += 1
    return candidate


def _split_reasoning(scenes: list[dict]) -> None:
    index = next((i for i, scene in enumerate(scenes) if scene["type"] == "reasoning_chain"), None)
    if index is None:
        return
    target = scenes[index]
    nodes = target.get("nodes", [])
    if len(nodes) < 3:
        return
    first, second = copy.deepcopy(target), copy.deepcopy(target)
    midpoint = max(2, len(nodes) // 2)
    first["nodes"] = nodes[:midpoint]
    second["nodes"] = nodes[midpoint - 1:]
    first["narration"], second["narration"] = _split_narration(target["narration"])
    second["id"] = _new_scene_id(scenes, target["id"] + "_reveal")
    scenes[index:index + 1] = [first, second]


def _split_comparison(scenes: list[dict]) -> None:
    index = next((i for i, scene in enumerate(scenes) if scene["type"] == "before_after"), None)
    if index is None:
        return
    target = scenes[index]
    build, complete = copy.deepcopy(target), copy.deepcopy(target)
    words = target["after"].split()
    build["after"] = " ".join(words[:max(4, len(words) // 2)]).rstrip(" ,;:") + "…"
    build["narration"] = "Build the improved answer from its main claim."
    complete["id"] = _new_scene_id(scenes, target["id"] + "_complete")
    complete["narration"] = "Now reveal the complete improved answer. " + target["narration"]
    scenes[index:index + 1] = [build, complete]


def _split_problem(scenes: list[dict]) -> None:
    index = next((i for i, scene in enumerate(scenes) if scene["type"] == "sentence_highlight"), None)
    if index is None:
        return
    target = scenes[index]
    first, second = copy.deepcopy(target), copy.deepcopy(target)
    first["narration"], second["narration"] = _split_narration(target["narration"])
    second["id"] = _new_scene_id(scenes, target["id"] + "_focus")
    second["highlight"] = "Focus on the exact weakness"
    scenes[index:index + 1] = [first, second]


def _retime_short_scenes(scenes: list[dict]) -> None:
    for scene in scenes:
        words = len(scene.get("narration", "").split())
        scene["duration"] = round(max(.8, min(6.0, words / 2.6 + .6)), 3)
    total = sum(scene["duration"] for scene in scenes)
    if total < 20:
        missing = 20 - total
        for scene in scenes:
            addition = min(missing, 6.0 - scene["duration"])
            scene["duration"] += addition
            missing -= addition
            if missing <= 0:
                break


def create_storyboard_variant(storyboard: Storyboard, strategy: str) -> Storyboard:
    """Create structural diversity before retention optimization begins."""
    scenes = [scene.model_dump(mode="json") for scene in storyboard.scenes]
    if strategy == "progressive_reveal":
        _split_reasoning(scenes); _split_comparison(scenes)
    elif strategy == "micro_scenes":
        _split_problem(scenes); _split_reasoning(scenes); _split_comparison(scenes)
    elif strategy == "payoff_first_reveal":
        _split_reasoning(scenes); _split_comparison(scenes)
        payoff = [scene for scene in scenes if scene["type"] == "before_after"]
        scenes = [scene for scene in scenes if scene["type"] != "before_after"]
        solution_index = next((i for i, scene in enumerate(scenes) if scene["type"] == "reasoning_chain"), 2)
        scenes[solution_index:solution_index] = payoff
    elif strategy == "hook_problem_steps":
        _split_problem(scenes); _split_reasoning(scenes)
        hook = next((scene for scene in scenes if scene["type"] == "title_card"), None)
        if hook:
            hook["subtitle"] = "Spot the problem, then build the fix"
    else:
        _split_reasoning(scenes)
    _retime_short_scenes(scenes)
    return Storyboard(duration_target=sum(scene["duration"] for scene in scenes), scenes=scenes)


def ai_available(api_key_env: str = "OPENAI_API_KEY") -> bool:
    return bool(os.getenv(api_key_env))
