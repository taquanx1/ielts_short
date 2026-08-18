"""Central cost accounting for the pipeline.

Every priced API call is converted to USD in this module so the per-record
``usage`` blocks and the run-level ``cost.json`` can never disagree about rates
or rounding. Two providers are billed:

* OpenAI (Stage 1 only) — priced per token from :data:`MODEL_PRICING`.
* ElevenLabs (Stage 3 only) — priced per character in :mod:`ielts_short.tts`.

Stage 2 (retention optimizer) and QA are local compute: they cost nothing but
their wall time is still reported so a slow run can be attributed.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable, Optional

# USD per 1,000,000 tokens, as published by OpenAI. Update here when list
# pricing changes — nothing else in the codebase hardcodes a token rate.
MODEL_PRICING = {
    "gpt-5": {"input": 1.25, "cached_input": 0.125, "output": 10.00},
    "gpt-5-mini": {"input": 0.25, "cached_input": 0.025, "output": 2.00},
    "gpt-5-nano": {"input": 0.05, "cached_input": 0.005, "output": 0.40},
    "gpt-4.1": {"input": 2.00, "cached_input": 0.50, "output": 8.00},
    "gpt-4.1-mini": {"input": 0.40, "cached_input": 0.10, "output": 1.60},
    "gpt-4.1-nano": {"input": 0.10, "cached_input": 0.025, "output": 0.40},
    "gpt-4o": {"input": 2.50, "cached_input": 1.25, "output": 10.00},
    "gpt-4o-mini": {"input": 0.15, "cached_input": 0.075, "output": 0.60},
}
FALLBACK_MODEL = "gpt-5-mini"

TOKEN_FIELDS = ("input_tokens", "cached_input_tokens", "uncached_input_tokens",
                "output_tokens", "reasoning_tokens", "total_tokens")


def pricing_for(model: str) -> tuple[dict, str]:
    """Return (rates, source) for a model, tolerating dated snapshot suffixes."""
    if model in MODEL_PRICING:
        return MODEL_PRICING[model], "table"
    prefixes = [name for name in MODEL_PRICING if model.startswith(name)]
    if prefixes:
        best = max(prefixes, key=len)
        return MODEL_PRICING[best], f"prefix:{best}"
    return MODEL_PRICING[FALLBACK_MODEL], f"fallback:{FALLBACK_MODEL}"


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def tokens_from_usage(usage: Any) -> dict:
    """Read an OpenAI Responses ``usage`` object defensively.

    ``input_tokens`` already includes the cached prefix, so the uncached
    remainder is what gets billed at the full input rate.
    """
    input_tokens = _int(getattr(usage, "input_tokens", None))
    output_tokens = _int(getattr(usage, "output_tokens", None))
    cached = _int(getattr(getattr(usage, "input_tokens_details", None), "cached_tokens", None))
    reasoning = _int(getattr(getattr(usage, "output_tokens_details", None), "reasoning_tokens", None))
    cached = min(cached, input_tokens)
    total = _int(getattr(usage, "total_tokens", None)) or (input_tokens + output_tokens)
    return {
        "input_tokens": input_tokens,
        "cached_input_tokens": cached,
        "uncached_input_tokens": input_tokens - cached,
        "output_tokens": output_tokens,
        "reasoning_tokens": reasoning,
        "total_tokens": total,
    }


def llm_call_cost(model: str, usage: Any, operation: str) -> dict:
    """Price one LLM call. Never raises — an unbilled call must not kill a run."""
    rates, source = pricing_for(model)
    tokens = tokens_from_usage(usage)
    cost = (tokens["uncached_input_tokens"] / 1_000_000 * rates["input"]
            + tokens["cached_input_tokens"] / 1_000_000 * rates["cached_input"]
            + tokens["output_tokens"] / 1_000_000 * rates["output"])
    return {
        "operation": operation,
        "model": model,
        "cost_usd": round(cost, 8),
        "pricing_source": source,
        "usage_reported": usage is not None,
        **tokens,
    }


def empty_llm_usage(model: Optional[str] = None, note: str = "") -> dict:
    usage = {"calls": 0, "cost_usd": 0.0, **{field: 0 for field in TOKEN_FIELDS},
             "by_operation": {}}
    if model:
        usage["model"] = model
    if note:
        usage["note"] = note
    return usage


def merge_llm(records: Iterable[dict]) -> dict:
    """Aggregate individual priced calls into one usage block."""
    records = list(records)
    merged = empty_llm_usage()
    merged["calls"] = len(records)
    merged["cost_usd"] = round(sum(record.get("cost_usd", 0.0) for record in records), 8)
    for field in TOKEN_FIELDS:
        merged[field] = sum(_int(record.get(field)) for record in records)
    by_operation: dict = {}
    for record in records:
        bucket = by_operation.setdefault(
            record.get("operation", "unknown"),
            {"calls": 0, "cost_usd": 0.0, "input_tokens": 0, "output_tokens": 0},
        )
        bucket["calls"] += 1
        bucket["cost_usd"] = round(bucket["cost_usd"] + record.get("cost_usd", 0.0), 8)
        bucket["input_tokens"] += _int(record.get("input_tokens"))
        bucket["output_tokens"] += _int(record.get("output_tokens"))
    merged["by_operation"] = by_operation
    models = {record.get("model") for record in records if record.get("model")}
    if len(models) == 1:
        merged["model"] = models.pop()
    return merged


def attributed_llm_usage(shared: list[dict], own: list[dict], shared_across: int) -> dict:
    """Per-candidate LLM cost.

    A source note's ``extract``/``lesson`` calls are made once but feed every
    structural variant of that note, so their cost is divided across the
    variants. ``cost_usd`` is therefore additive: summing it over every
    candidate reproduces the true Stage 1 total exactly.
    """
    shared_across = max(shared_across, 1)
    shared_agg = merge_llm(shared)
    own_agg = merge_llm(own)
    usage = merge_llm(list(shared) + list(own))
    usage.update({
        "cost_usd": round(shared_agg["cost_usd"] / shared_across + own_agg["cost_usd"], 8),
        "cost_basis": "amortized_shared_plus_own",
        "shared_source_cost_usd": shared_agg["cost_usd"],
        "shared_across_variants": shared_across,
        "own_cost_usd": own_agg["cost_usd"],
        "calls_detail": list(shared) + list(own),
    })
    return usage


def tts_totals(details: Iterable[dict]) -> dict:
    """Sum per-request ElevenLabs usage.

    Two figures are reported on purpose. ``estimated_cost_usd`` is what the
    pipeline bills (``len(text)`` x configured rate), while
    ``provider_reported_*`` applies the same rate to the ``character-cost``
    header ElevenLabs actually returns. They differ, and the difference is
    real money, so both are surfaced rather than one silently winning.
    """
    details = list(details)
    characters = sum(_int(item.get("characters")) for item in details)
    provider_characters = sum(_int(item.get("provider_character_cost")) for item in details)
    estimated = round(sum(float(item.get("estimated_cost_usd") or 0.0) for item in details), 8)
    ratio = (provider_characters / characters) if characters else 0.0
    return {
        "requests": len(details),
        "characters": characters,
        "estimated_cost_usd": estimated,
        "provider_reported_characters": provider_characters,
        "provider_reported_cost_usd": round(estimated * ratio, 8),
        "elapsed_seconds": round(sum(float(item.get("elapsed_seconds") or 0.0) for item in details), 3),
        "providers": sorted({str(item.get("provider")) for item in details if item.get("provider")}),
        "note": ("estimated_cost_usd bills raw len(text); provider_reported_cost_usd "
                 "applies the same rate to ElevenLabs' character-cost header"),
    }


def _stage_usage(summary: dict) -> dict:
    return (summary or {}).get("usage") or {}


def build_cost_report(config, invocation: dict, ideas: dict, optimized: dict,
                      rendered: dict) -> dict:
    """Assemble ``cost.json`` from the three stage summaries.

    Totals come from the stage accumulators, not from summing rendered videos:
    with ``--ideas 30 --top-n 10`` the LLM cost of the 20 discarded candidates
    is real and must appear in the total.
    """
    ideas_usage = _stage_usage(ideas)
    optimizer_usage = _stage_usage(optimized)
    renderer_usage = _stage_usage(rendered)

    idea_llm = ideas_usage.get("llm") or empty_llm_usage()
    tts = renderer_usage.get("tts") or tts_totals([])
    qa = renderer_usage.get("qa") or {"videos_inspected": 0, "wall_time_seconds": 0.0, "cost_usd": 0.0}

    llm_cost = round(float(idea_llm.get("cost_usd") or 0.0), 6)
    tts_cost = round(float(tts.get("estimated_cost_usd") or 0.0), 6)
    stage_seconds = {
        "idea_generator": round(float(ideas_usage.get("wall_time_seconds") or 0.0), 3),
        "optimizer": round(float(optimizer_usage.get("wall_time_seconds") or 0.0), 3),
        "renderer": round(float(renderer_usage.get("wall_time_seconds") or 0.0), 3),
    }

    per_video = renderer_usage.get("by_video") or []
    rendered_llm = round(sum(float(v.get("llm_cost_usd") or 0.0) for v in per_video), 6)

    report = {
        "schema": "ielts_short.cost/1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "invocation": invocation,
        "totals": {
            "total_cost_usd": round(llm_cost + tts_cost, 6),
            "llm_cost_usd": llm_cost,
            "tts_cost_usd": tts_cost,
            "qa_cost_usd": 0.0,
            "total_cost_usd_provider_reported": round(
                llm_cost + float(tts.get("provider_reported_cost_usd") or 0.0), 6),
            "wall_time_seconds": round(sum(stage_seconds.values()), 3),
            "videos_rendered": len(per_video),
            "cost_per_rendered_video_usd": round(
                (llm_cost + tts_cost) / len(per_video), 6) if per_video else None,
        },
        "stages": {
            "idea_generator": {
                "wall_time_seconds": stage_seconds["idea_generator"],
                "cost_usd": llm_cost,
                "mode": ideas.get("mode"),
                "source_ideas": ideas.get("source_ideas", 0),
                "candidates_created": ideas.get("created", 0),
                "skipped": ideas.get("skipped", 0),
                "failed": ideas.get("failed", 0),
                "llm": idea_llm,
            },
            "optimizer": {
                "wall_time_seconds": stage_seconds["optimizer"],
                "cost_usd": 0.0,
                "candidates": optimized.get("candidates", 0),
                "selected": optimized.get("selected", 0),
                "filtered": optimized.get("filtered", 0),
                "note": "heuristic critics and mutations only — no API calls",
            },
            "renderer": {
                "wall_time_seconds": stage_seconds["renderer"],
                "cost_usd": tts_cost,
                "videos": len(per_video),
                "success": rendered.get("success", 0),
                "needs_review": rendered.get("needs_review", 0),
                "failed": rendered.get("failed", 0),
                "tts": tts,
            },
            "qa": {
                "wall_time_seconds": round(float(qa.get("wall_time_seconds") or 0.0), 3),
                "cost_usd": 0.0,
                "videos_inspected": qa.get("videos_inspected", 0),
                "variants_inspected": qa.get("variants_inspected", 0),
                "note": "local ffmpeg frame extraction + PIL analysis — no paid API",
            },
        },
        "per_source_idea": ideas_usage.get("by_source") or [],
        "per_video": per_video,
        "discarded_candidates": {
            "count": max(ideas.get("created", 0) - len(per_video), 0),
            "llm_cost_usd": round(max(llm_cost - rendered_llm, 0.0), 6),
            "note": ("LLM spend on candidates that were compiled but lost the ranking "
                     "tournament, or whose source note was judged unsuitable"),
        },
        "pricing": {
            "llm": {
                "model": getattr(getattr(config, "openai", None), "model", None),
                "usd_per_1m_tokens": dict(pricing_for(
                    getattr(getattr(config, "openai", None), "model", "") or FALLBACK_MODEL)[0]),
                "resolution": pricing_for(
                    getattr(getattr(config, "openai", None), "model", "") or FALLBACK_MODEL)[1],
            },
            "tts": {
                "model": getattr(getattr(config, "elevenlabs", None), "model", None),
                "flash_usd_per_1000_characters": getattr(
                    getattr(config, "elevenlabs", None), "flash_cost_per_1000_characters_usd", None),
                "standard_usd_per_1000_characters": getattr(
                    getattr(config, "elevenlabs", None), "standard_cost_per_1000_characters_usd", None),
            },
        },
    }
    return report
