from __future__ import annotations

import copy
import math
import re
from typing import Any, Dict, List, Tuple

from pydantic import ValidationError

from .models import Storyboard


IMMUTABLE_PATHS = [
    "$.source.curated_content.band6_problem",
    "$.source.curated_content.band7_target",
    "$.source.curated_content.sources",
    "$.source.curated_content.micro_method",
    "$.lesson.learning_objective",
    "$.lesson.weak_example",
    "$.lesson.strong_example",
    "$.lesson.grounded_claims",
]

ROLES = {
    "title_card": "hook",
    "sentence_highlight": "problem",
    "reasoning_chain": "solution",
    "before_after": "payoff",
    "cta": "cta",
}


def _words(value: str) -> int:
    return len(re.findall(r"\b[\w’'+-]+\b", value or ""))


def _onscreen_text(scene: dict) -> str:
    ignored = {"id", "type", "narration", "duration"}
    values = []
    for key, value in scene.items():
        if key in ignored:
            continue
        if isinstance(value, str):
            values.append(value)
        elif isinstance(value, list):
            values.extend(str(item) for item in value)
    return " ".join(values)


def extract_features(record: dict, use_storyboard_durations: bool = False) -> dict:
    cursor = 0.0
    scenes = []
    for scene_index, scene in enumerate(record["storyboard"]["scenes"]):
        nominal_duration = float(scene["duration"])
        narration_words = _words(scene.get("narration", ""))
        duration = nominal_duration if use_storyboard_durations else max(2.0, narration_words / 2.35 + (0.2 if scene_index == 0 else 0.9))
        screen = _onscreen_text(scene)
        role = "hook_problem" if scene_index == 0 and scene["type"] == "sentence_highlight" else ROLES.get(scene["type"], "content")
        item = {
            "id": scene["id"], "start": round(cursor, 3), "end": round(cursor + duration, 3),
            "duration": duration, "role": role, "type": scene["type"],
            "nominal_duration": nominal_duration,
            "spoken_words": narration_words,
            "words_per_second": round(narration_words / max(duration, .1), 3),
            "onscreen_words": _words(screen),
            "is_question": "?" in (scene.get("narration", "") + screen),
            "contains_number": bool(re.search(r"\d", scene.get("narration", "") + screen)),
            "contains_band_score": bool(re.search(r"band\s*\d", scene.get("narration", "") + screen, re.I)),
            "contains_problem": role == "problem" or "weak" in scene.get("narration", "").lower(),
            "contains_payoff": role == "payoff",
            "redundancy_proxy": round(min(narration_words, _words(screen)) / max(narration_words, 1), 3),
        }
        scenes.append(item)
        cursor += duration
    by_role = {scene["role"]: scene for scene in scenes}
    if "hook_problem" in by_role:
        by_role["hook"] = by_role["problem"] = by_role["hook_problem"]
    return {
        "video_id": record["source"]["source_id"],
        "duration": round(cursor, 3),
        "scenes": scenes,
        "global": {
            "hook_duration": by_role.get("hook", {}).get("duration"),
            "time_to_problem": by_role.get("problem", {}).get("start"),
            "time_to_solution": by_role.get("solution", {}).get("start"),
            "time_to_payoff": by_role.get("payoff", {}).get("start"),
            "max_scene_duration": max((s["duration"] for s in scenes), default=0),
            "mean_scene_duration": round(cursor / max(len(scenes), 1), 3),
            "cta_ratio": round(by_role.get("cta", {}).get("duration", 0) / max(cursor, .1), 3),
            "visual_state_changes": len(scenes),
        },
    }


def run_critics(features: dict) -> dict:
    scenes, global_features = features["scenes"], features["global"]
    hook = next((s for s in scenes if s["role"] in {"hook", "hook_problem"}), {})
    long_scenes = [s["id"] for s in scenes if s["duration"] > 6]
    dense_scenes = [s["id"] for s in scenes if s["onscreen_words"] > 28]
    return {
        "hook": {
            "score": max(0, 100 - max(0, hook.get("spoken_words", 0) - 12) * 5),
            "problems": (["Hook exceeds twelve spoken words."] if hook.get("spoken_words", 0) > 12 else []),
            "hypotheses": ["Show a concrete learner mistake during the opening seconds."],
        },
        "pacing": {
            "score": max(0, 100 - 8 * len(long_scenes) - (20 if global_features["cta_ratio"] > .12 else 0) - max(0, len(scenes) - 7) * 7),
            "problems": ([f"Long nominal scenes: {', '.join(long_scenes)}"] if long_scenes else []),
            "hypotheses": ["Remove redundant narration while retaining grounded examples."],
        },
        "cognitive": {
            "score": max(0, 100 - 10 * len(dense_scenes) - 8 * sum(1 for scene in scenes if scene["redundancy_proxy"] > .85)),
            "problems": ([f"Dense on-screen scenes: {', '.join(dense_scenes)}"] if dense_scenes else []),
            "hypotheses": ["Prefer concise on-screen wording and progressive structure."],
        },
        "narrative": {
            "score": max(0, 100 - max(0, (global_features["time_to_payoff"] or 0) / max(features["duration"], .1) - .35) * 100),
            "problems": (["Payoff begins late in the predicted viewing timeline."] if (global_features["time_to_payoff"] or 0) > features["duration"] * .5 else []),
            "hypotheses": ["Preview the corrected outcome earlier without changing the lesson claim."],
        },
        "grounding": {"score": 100, "problems": [], "hypotheses": []},
    }


def predict_retention(features: dict, critics: dict) -> dict:
    quality = sum(critics[name]["score"] for name in ("hook", "pacing", "cognitive", "narrative")) / 400
    duration = features["duration"]
    points = []
    for second in (1, 3, 6, 10, 15, 20, 30, 40, 60):
        if second > duration:
            continue
        survival = max(.05, min(.98, .97 * math.exp(-second * (.026 + (1 - quality) * .018))))
        points.append({"t": second, "survival": round(survival, 3)})
    hazards = []
    for scene in features["scenes"]:
        reasons = []
        if scene["duration"] > 6:
            reasons.append("scene exceeds six seconds")
        if scene["onscreen_words"] > 28:
            reasons.append("high reading load")
        if scene["redundancy_proxy"] > .8:
            reasons.append("narration and screen text may be repetitive")
        hazards.append({
            "range": f"{scene['start']:.1f}-{scene['end']:.1f}",
            "scene_id": scene["id"], "risk": "high" if len(reasons) >= 2 else "medium" if reasons else "low",
            "reasons": reasons,
        })
    return {"prediction_type": "HEURISTIC_PROXY_NOT_CALIBRATED", "survival_curve": points, "hazard_map": hazards}


def _immutable_snapshot(record: dict) -> dict:
    curated = record.get("source", {}).get("curated_content", {})
    lesson = record.get("lesson", {})
    return {
        "band6_problem": curated.get("band6_problem"), "band7_target": curated.get("band7_target"),
        "sources": curated.get("sources"), "learning_objective": lesson.get("learning_objective"),
        "micro_method": curated.get("micro_method"),
        "weak_example": lesson.get("weak_example"), "strong_example": lesson.get("strong_example"),
        "grounded_claims": lesson.get("grounded_claims"),
    }


def grounding_guardian(original: dict, candidate: dict) -> Tuple[bool, List[str]]:
    problems = []
    if _immutable_snapshot(original) != _immutable_snapshot(candidate):
        problems.append("An immutable teaching field changed.")
    narration = " ".join(s.get("narration", "") for s in candidate["storyboard"]["scenes"])
    if re.search(r"guarantee(?:d)?\s+(?:a\s+)?band|always\s+get\s+band", narration, re.I):
        problems.append("Candidate introduced an unsupported score guarantee.")
    methods = original.get("source", {}).get("curated_content", {}).get("micro_method") or []
    storyboard_text = str(candidate.get("storyboard", {})).lower()
    if methods and any(str(method).lower() not in storyboard_text for method in methods):
        problems.append("Candidate removed an essential method step.")
    try:
        Storyboard.model_validate(candidate["storyboard"])
    except (ValidationError, KeyError) as exc:
        problems.append(f"Candidate violates the storyboard schema: {exc}")
    return not problems, problems


def _trim_filler(text: str) -> str:
    text = re.sub(r"^(Now |Here is |Follow these steps:\s*|Use these steps:\s*)", "", text, flags=re.I)
    return re.sub(r"\s+", " ", text).strip()


def _split_words(text: str) -> Tuple[str, str]:
    words = text.split()
    middle = max(1, len(words) // 2)
    return " ".join(words[:middle]).rstrip(" ,;:") + ".", " ".join(words[middle:]).strip()


def _unique_scene_id(scenes: List[dict], base: str) -> str:
    used = {scene["id"] for scene in scenes}
    index, candidate = 2, base
    while candidate in used:
        candidate = f"{base}_{index}"; index += 1
    return candidate


def mutate(parent: dict, operator: str) -> dict:
    child = copy.deepcopy(parent)
    scenes = child["storyboard"]["scenes"]
    if operator == "CONSERVATIVE":
        for scene in scenes:
            if scene["type"] in {"sentence_highlight", "reasoning_chain", "before_after"}:
                scene["narration"] = _trim_filler(scene["narration"])
    elif operator == "HOOK_FIRST":
        hook = next((s for s in scenes if s["type"] == "title_card"), None)
        problem = next((s for s in scenes if s["type"] == "sentence_highlight"), None)
        if hook and problem:
            weak = child["lesson"]["weak_example"].split(".")[0]
            hook_text = f"Can you spot this writing mistake? {weak}"
            hook["title"] = "Can you spot this writing mistake?"
            hook["narration"] = hook_text
            problem["narration"] = _trim_filler(problem["narration"])
    elif operator == "COMPRESSION":
        for scene in scenes:
            narration = _trim_filler(scene["narration"])
            words = narration.split()
            if len(words) > 34 and scene["type"] not in {"before_after", "cta"}:
                narration = " ".join(words[:34]).rstrip(" ,;:") + "."
            scene["narration"] = narration
    elif operator == "PAYOFF_EARLY":
        payoff_index = next((i for i, scene in enumerate(scenes) if scene["type"] == "before_after"), None)
        solution_index = next((i for i, scene in enumerate(scenes) if scene["type"] == "reasoning_chain"), None)
        if payoff_index is not None and solution_index is not None and payoff_index > solution_index:
            payoff = scenes.pop(payoff_index)
            scenes.insert(solution_index, payoff)
    elif operator == "SPLIT_LONG_SCENE":
        target_index = max(range(len(scenes)), key=lambda i: _words(scenes[i].get("narration", "")))
        target = scenes[target_index]
        if target["type"] not in {"title_card", "cta"} and len(scenes) < 8:
            first_text, second_text = _split_words(target["narration"])
            first, second = copy.deepcopy(target), copy.deepcopy(target)
            first["narration"], second["narration"] = first_text, second_text
            first["duration"] = max(2, target["duration"] / 2)
            second["duration"] = max(2, target["duration"] - first["duration"])
            second["id"] = _unique_scene_id(scenes, target["id"] + "_continuation")
            scenes[target_index:target_index + 1] = [first, second]
    elif operator == "PROGRESSIVE_REVEAL":
        index = next((i for i, scene in enumerate(scenes) if scene["type"] == "reasoning_chain" and len(scene.get("nodes", [])) > 2), None)
        if index is not None and len(scenes) < 8:
            target = scenes[index]
            first, second = copy.deepcopy(target), copy.deepcopy(target)
            first["nodes"] = target["nodes"][:2]
            second["nodes"] = target["nodes"]
            first["narration"], second["narration"] = _split_words(target["narration"])
            first["duration"] = max(2, target["duration"] / 2)
            second["duration"] = max(2, target["duration"] - first["duration"])
            second["id"] = _unique_scene_id(scenes, target["id"] + "_reveal")
            scenes[index:index + 1] = [first, second]
    elif operator == "HOOK_MERGE_WITH_PROBLEM":
        hook_index = next((i for i, scene in enumerate(scenes) if scene["type"] == "title_card"), None)
        problem_index = next((i for i, scene in enumerate(scenes) if scene["type"] == "sentence_highlight"), None)
        if hook_index is not None and problem_index is not None:
            hook, problem = scenes[hook_index], scenes[problem_index]
            merged = copy.deepcopy(problem)
            merged["id"] = hook["id"]
            merged["narration"] = hook["narration"] + " " + _trim_filler(problem["narration"])
            merged["duration"] = min(15, hook["duration"] + problem["duration"])
            for index in sorted((hook_index, problem_index), reverse=True): scenes.pop(index)
            scenes.insert(0, merged)
    elif operator == "PAYOFF_PREVIEW":
        hook = next((scene for scene in scenes if scene["type"] == "title_card"), None)
        if hook:
            preview = child["lesson"]["strong_example"].split(",")[0][:75]
            hook["subtitle"] = f"Preview: {preview}"
            hook["narration"] = hook["narration"].rstrip(".") + ". Watch the correction appear."
    elif operator == "CTA_COMPRESS":
        cta = next(scene for scene in scenes if scene["type"] == "cta")
        cta["narration"] = "Follow for IELTS tips. Practice free at DearKiwi.com."
        cta["duration"] = max(2, min(cta["duration"], 3))
        # Preserve the 30-second semantic contract without adding silent render time.
        solution = next((scene for scene in scenes if scene["type"] == "reasoning_chain"), scenes[0])
        solution["duration"] += 4
    elif operator == "NARRATION_SCREEN_DEDUPLICATION":
        problem = next((scene for scene in scenes if scene["type"] == "sentence_highlight"), None)
        payoff = next((scene for scene in scenes if scene["type"] == "before_after"), None)
        curated = child.get("source", {}).get("curated_content", {})
        if problem:
            problem["narration"] = str(curated.get("band6_problem") or "Notice the specific weakness in this Band 6 example.")
        if payoff:
            payoff["narration"] = str(curated.get("band7_target") or "The revised version now demonstrates the lesson objective clearly.")
    elif operator == "EXAMPLE_BUILD":
        index = next((i for i, scene in enumerate(scenes) if scene["type"] == "before_after"), None)
        if index is not None and len(scenes) < 8:
            target = scenes[index]
            words = target["after"].split()
            partial = " ".join(words[:max(4, len(words) // 2)]).rstrip(" ,;:") + "…"
            build, complete = copy.deepcopy(target), copy.deepcopy(target)
            build["after"] = partial
            build["narration"] = "Build the improved answer from its main claim."
            complete["id"] = _unique_scene_id(scenes, target["id"] + "_complete")
            complete["narration"] = "Now reveal the complete improved answer."
            build["duration"] = max(2, target["duration"] / 2)
            complete["duration"] = max(2, target["duration"] - build["duration"])
            scenes[index:index + 1] = [build, complete]
    elif operator == "SCENE_TYPE_SEARCH":
        index = next((i for i, scene in enumerate(scenes) if scene["type"] == "reasoning_chain"), None)
        if index is not None:
            target = scenes[index]
            midpoint = max(2, len(target["nodes"]) // 2)
            scenes[index] = {
                "id": target["id"], "type": "before_after", "duration": target["duration"],
                "narration": target["narration"],
                "before": " → ".join(target["nodes"][:midpoint]),
                "after": " → ".join(target["nodes"][midpoint:]),
            }
    child.setdefault("ranking", {}).setdefault("optimization", {})["mutations"] = \
        child["ranking"].get("optimization", {}).get("mutations", []) + [operator]
    return child


def score_candidate(record: dict, use_actual_timing: bool = False) -> Tuple[float, dict, dict, dict]:
    features = extract_features(record, use_actual_timing)
    critics = run_critics(features)
    retention = predict_retention(features, critics)
    base = sum(critics[name]["score"] for name in ("hook", "pacing", "cognitive", "narrative")) / 4
    completion = retention["survival_curve"][-1]["survival"] if retention["survival_curve"] else .5
    score = round(base * .65 + completion * 100 * .35, 3)
    return score, features, critics, retention


def tournament(candidates: List[dict]) -> List[dict]:
    evaluated = []
    for candidate in candidates:
        score, features, critics, retention = score_candidate(candidate)
        evaluated.append({"candidate": candidate, "proxy_score": score, "features": features, "critics": critics, "retention": retention, "elo": 1500.0})
    for i, left in enumerate(evaluated):
        for right in evaluated[i + 1:]:
            actual = 1.0 if left["proxy_score"] > right["proxy_score"] else .0 if left["proxy_score"] < right["proxy_score"] else .5
            expected = 1 / (1 + 10 ** ((right["elo"] - left["elo"]) / 400))
            delta = 24 * (actual - expected)
            left["elo"] += delta; right["elo"] -= delta
    return sorted(evaluated, key=lambda item: (item["elo"], item["proxy_score"]), reverse=True)


def optimize_video(record: dict, rounds: int = 2, population_size: int = 4) -> Tuple[dict, dict, List[dict]]:
    original = copy.deepcopy(record)
    baseline_score, baseline_features, baseline_critics, baseline_retention = score_candidate(original)
    population = [original]
    audit_rounds = []
    operators = [
        "CONSERVATIVE", "HOOK_FIRST", "COMPRESSION", "PAYOFF_EARLY",
        "SPLIT_LONG_SCENE", "PROGRESSIVE_REVEAL", "HOOK_MERGE_WITH_PROBLEM",
        "PAYOFF_PREVIEW", "CTA_COMPRESS", "NARRATION_SCREEN_DEDUPLICATION",
        "EXAMPLE_BUILD", "SCENE_TYPE_SEARCH",
    ]
    for generation in range(1, min(rounds, 3) + 1):
        children = []
        rejected = []
        for parent in population:
            for operator in operators[:population_size]:
                child = mutate(parent, operator)
                valid, problems = grounding_guardian(original, child)
                if valid:
                    children.append(child)
                else:
                    rejected.append({"operator": operator, "problems": problems})
        ranked = tournament(children or population)
        population = [item["candidate"] for item in ranked[:2]]
        audit_rounds.append({
            "generation": generation, "rejected": rejected,
            "candidates": [item["candidate"] for item in ranked],
            "scores": [{"mutations": item["candidate"]["ranking"].get("optimization", {}).get("mutations", []), "proxy_score": item["proxy_score"], "elo": round(item["elo"], 2)} for item in ranked],
        })
    finalists = tournament(population)
    winner = copy.deepcopy(finalists[0]["candidate"])
    final = finalists[0]
    winner["status"] = "optimized_candidate"
    winner["optimization_constraints"] = {
        "immutable_paths": IMMUTABLE_PATHS, "preserve_learning_objective": True,
        "no_new_factual_claims": True,
    }
    winner["ranking"].update({
        "score": final["proxy_score"], "rank": 1,
        "features": {name: round(final["critics"][name]["score"] / 100, 3) for name in ("hook", "pacing", "cognitive", "narrative", "grounding")},
        "retention_prediction": final["retention"],
        "optimization": {
            **winner["ranking"].get("optimization", {}), "parent": "video.json",
            "generation": len(audit_rounds), "optimizer": "deterministic_evolutionary_v1",
        },
    })
    report = {
        "optimizer": "deterministic_evolutionary_v1", "rounds": len(audit_rounds),
        "prediction_warning": "Proxy retention estimates are heuristic and not statistically calibrated.",
        "baseline": {"score": baseline_score, "features": baseline_features, "critics": baseline_critics, "retention": baseline_retention},
        "final": {"score": final["proxy_score"], "features": final["features"], "critics": final["critics"], "retention": final["retention"]},
        "rounds_detail": audit_rounds,
        "preview_evaluation": {"status": "not_run", "reason": "No multimodal preview evaluator is configured."},
    }
    return winner, report, audit_rounds
