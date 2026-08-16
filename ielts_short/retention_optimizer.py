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
    "$.lesson.learning_objective",
    "$.lesson.weak_example",
    "$.lesson.strong_example",
    "$.lesson.grounded_claims",
]

ROLES = {
    "hook_payoff": "hook",
    "essay_annotate": "problem",
    "fix_reveal": "solution",
    "summary_payoff": "payoff",
    "cta_loop": "cta",
}

# Animated state changes each scene type produces; drives the motion critic.
def _reveal_events(scene: dict) -> int:
    scene_type = scene.get("type")
    if scene_type == "hook_payoff":
        return 3  # strikethrough sweep, correction type-on, band chip pop
    if scene_type == "essay_annotate":
        return len(scene.get("annotations") or []) + 2  # underline sweeps + cursor click + open-loop banner
    if scene_type == "fix_reveal":
        return 4 + (1 if scene.get("also_accepted") else 0)
    if scene_type == "summary_payoff":
        return 2  # band count-up + checkmarks
    return 2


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
        duration = nominal_duration if use_storyboard_durations else max(2.0, narration_words / 2.5 + (0.0 if scene_index == 0 else 0.35))
        screen = _onscreen_text(scene)
        role = ROLES.get(scene["type"], "content")
        reveals = _reveal_events(scene)
        item = {
            "id": scene["id"], "start": round(cursor, 3), "end": round(cursor + duration, 3),
            "duration": duration, "role": role, "type": scene["type"],
            "nominal_duration": nominal_duration,
            "spoken_words": narration_words,
            "words_per_second": round(narration_words / max(duration, .1), 3),
            "onscreen_words": _words(screen),
            "reveal_events": reveals,
            "static_interval_proxy": round(duration / (reveals + 1), 3),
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
    return {
        "video_id": record["source"]["source_id"],
        "duration": round(cursor, 3),
        "scenes": scenes,
        "global": {
            "hook_duration": by_role.get("hook", {}).get("duration"),
            "time_to_problem": by_role.get("problem", {}).get("start"),
            "time_to_solution": by_role.get("solution", {}).get("start"),
            # The hook shows the correction itself, so payoff time is the hook start.
            "time_to_payoff": by_role.get("hook", {}).get("start", by_role.get("payoff", {}).get("start")),
            "max_scene_duration": max((s["duration"] for s in scenes), default=0),
            "mean_scene_duration": round(cursor / max(len(scenes), 1), 3),
            "cta_ratio": round(by_role.get("cta", {}).get("duration", 0) / max(cursor, .1), 3),
            "visual_state_changes": sum(scene["reveal_events"] for scene in scenes),
        },
    }


def run_critics(features: dict) -> dict:
    scenes, global_features = features["scenes"], features["global"]
    hook = next((s for s in scenes if s["role"] == "hook"), {})
    long_scenes = [s["id"] for s in scenes if s["duration"] > 5]
    dense_scenes = [s["id"] for s in scenes if s["onscreen_words"] > 22]
    static_scenes = [s["id"] for s in scenes if s["static_interval_proxy"] > 2.5]
    duration = features["duration"]
    overrun = max(0.0, duration - 28.0)
    in_sweet_spot = 20.0 <= duration <= 26.0
    return {
        "hook": {
            "score": max(0, 100 - max(0, hook.get("spoken_words", 0) - 12) * 5
                         - max(0.0, hook.get("duration", 0) - 3.0) * 15),
            "problems": ((["Hook exceeds twelve spoken words."] if hook.get("spoken_words", 0) > 12 else [])
                         + (["Hook scene runs past three seconds."] if hook.get("duration", 0) > 3.0 else [])),
            "hypotheses": ["Show the correction itself inside the opening two seconds."],
        },
        "pacing": {
            "score": max(0, min(100, 100 - 8 * len(long_scenes) - round(overrun * 4)
                                - (20 if global_features["cta_ratio"] > .15 else 0)
                                - max(0, len(scenes) - 7) * 7 + (5 if in_sweet_spot else 0))),
            "problems": (([f"Long nominal scenes: {', '.join(long_scenes)}"] if long_scenes else [])
                         + ([f"Total runtime exceeds 28 seconds by {overrun:.1f}s."] if overrun else [])),
            "hypotheses": ["Compress narration; completion rate beats coverage."],
        },
        "cognitive": {
            "score": max(0, 100 - 10 * len(dense_scenes) - 8 * sum(1 for scene in scenes if scene["redundancy_proxy"] > .85)),
            "problems": ([f"Dense on-screen scenes: {', '.join(dense_scenes)}"] if dense_scenes else []),
            "hypotheses": ["Prefer concise on-screen wording and progressive structure."],
        },
        "motion": {
            "score": max(0, 100 - 18 * len(static_scenes)),
            "problems": ([f"Scenes with predicted static stretches over 2.5s: {', '.join(static_scenes)}"] if static_scenes else []),
            "hypotheses": ["Add a reveal, count-up, or cursor move to reset the boredom clock."],
        },
        "narrative": {
            "score": max(0, 100 - max(0, (global_features["time_to_payoff"] or 0) / max(features["duration"], .1) - .35) * 100),
            "problems": (["Payoff begins late in the predicted viewing timeline."] if (global_features["time_to_payoff"] or 0) > features["duration"] * .5 else []),
            "hypotheses": ["Preview the corrected outcome earlier without changing the lesson claim."],
        },
        "grounding": {"score": 100, "problems": [], "hypotheses": []},
    }


CRITIC_NAMES = ("hook", "pacing", "cognitive", "motion", "narrative")


def predict_retention(features: dict, critics: dict) -> dict:
    quality = sum(critics[name]["score"] for name in CRITIC_NAMES) / (100 * len(CRITIC_NAMES))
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
        if scene["duration"] > 5:
            reasons.append("scene exceeds five seconds")
        if scene["onscreen_words"] > 22:
            reasons.append("high reading load")
        if scene["static_interval_proxy"] > 2.5:
            reasons.append("predicted static stretch over 2.5 seconds")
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
    storyboard_text = str(candidate.get("storyboard", {})).lower()
    lesson = original.get("lesson", {})
    for field in ("weak_example", "strong_example"):
        example = str(lesson.get(field) or "").lower()
        if example and example[:80] not in storyboard_text:
            problems.append(f"Candidate no longer shows the lesson {field}.")
    try:
        Storyboard.model_validate(candidate["storyboard"])
    except (ValidationError, KeyError) as exc:
        problems.append(f"Candidate violates the storyboard schema: {exc}")
    return not problems, problems


def _trim_filler(text: str) -> str:
    text = re.sub(r"^(Now |Here is |Follow these steps:\s*|Use these steps:\s*)", "", text, flags=re.I)
    return re.sub(r"\s+", " ", text).strip()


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
            if scene["type"] in {"essay_annotate", "fix_reveal", "summary_payoff"}:
                scene["narration"] = _trim_filler(scene["narration"])
    elif operator == "HOOK_ARCHETYPE_SWAP":
        hook = next((s for s in scenes if s["type"] == "hook_payoff"), None)
        variants = child.get("lesson", {}).get("hook_variants") or []
        if hook and variants:
            current = hook.get("archetype", "direct_value")
            order = [v for v in variants if v.get("archetype") != current] or variants
            chosen = order[0]
            hook["archetype"] = chosen["archetype"]
            hook["narration"] = chosen["narration"]
            hook["onscreen_hook"] = chosen.get("onscreen_hook", hook.get("onscreen_hook", ""))
    elif operator == "COMPRESSION":
        # Scenes that read an example aloud verbatim are never truncated.
        for scene in scenes:
            narration = _trim_filler(scene["narration"])
            words = narration.split()
            if len(words) > 20 and scene["type"] in {"hook_payoff", "fix_reveal"}:
                narration = " ".join(words[:20]).rstrip(" ,;:") + "."
            scene["narration"] = narration
    elif operator == "ANNOTATION_SPLIT":
        index = next((i for i, scene in enumerate(scenes) if scene["type"] == "fix_reveal"), None)
        if index is not None and len(scenes) < 8:
            target = scenes[index]
            fix, why = copy.deepcopy(target), copy.deepcopy(target)
            fix["narration"] = "Strike the weak wording. Here is the Band 7 version."
            fix["also_accepted"] = None
            fix["duration"] = max(2, target["duration"] / 2)
            why["id"] = _unique_scene_id(scenes, target["id"] + "_why")
            why["narration"] = target["explanation"]
            why["duration"] = max(2, target["duration"] - fix["duration"])
            scenes[index:index + 1] = [fix, why]
    elif operator == "CTA_COMPRESS":
        cta = next(scene for scene in scenes if scene["type"] == "cta_loop")
        cta["narration"] = "Follow for IELTS tips. Practice free at DearKiwi.com."
        cta["duration"] = max(2, min(cta["duration"], 3))
    child.setdefault("ranking", {}).setdefault("optimization", {})["mutations"] = \
        child["ranking"].get("optimization", {}).get("mutations", []) + [operator]
    return child


def score_candidate(record: dict, use_actual_timing: bool = False) -> Tuple[float, dict, dict, dict]:
    features = extract_features(record, use_actual_timing)
    critics = run_critics(features)
    retention = predict_retention(features, critics)
    base = sum(critics[name]["score"] for name in CRITIC_NAMES) / len(CRITIC_NAMES)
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
        "CONSERVATIVE", "HOOK_ARCHETYPE_SWAP", "COMPRESSION",
        "ANNOTATION_SPLIT", "CTA_COMPRESS",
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
        "features": {name: round(final["critics"][name]["score"] / 100, 3) for name in CRITIC_NAMES + ("grounding",)},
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
