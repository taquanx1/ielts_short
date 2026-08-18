import json
from types import SimpleNamespace
from unittest.mock import patch

from ielts_short.ai import AICompiler
from ielts_short.costs import (attributed_llm_usage, build_cost_report, llm_call_cost,
                               merge_llm, pricing_for, tts_totals)
from ielts_short.models import QAReport
from ielts_short.stages.idea_generator import generate_ideas
from ielts_short.stages.optimizer import optimize_and_rank
from ielts_short.stages.renderer import render_ranked


def fake_usage(input_tokens, output_tokens, cached=0, reasoning=0):
    return SimpleNamespace(
        input_tokens=input_tokens, output_tokens=output_tokens,
        total_tokens=input_tokens + output_tokens,
        input_tokens_details=SimpleNamespace(cached_tokens=cached),
        output_tokens_details=SimpleNamespace(reasoning_tokens=reasoning),
    )


def test_llm_call_cost_prices_cached_and_uncached_input_separately():
    # gpt-5-mini: $0.25/1M input, $0.025/1M cached input, $2.00/1M output.
    record = llm_call_cost("gpt-5-mini", fake_usage(10_000, 2_000, cached=4_000), "lesson")
    expected = 6_000 / 1e6 * 0.25 + 4_000 / 1e6 * 0.025 + 2_000 / 1e6 * 2.00
    assert record["cost_usd"] == round(expected, 8)
    assert record["uncached_input_tokens"] == 6_000
    assert record["operation"] == "lesson"
    assert record["pricing_source"] == "table"


def test_pricing_falls_back_for_dated_snapshots_and_unknown_models():
    assert pricing_for("gpt-5-mini-2026-01-01")[1] == "prefix:gpt-5-mini"
    assert pricing_for("some-unreleased-model")[1].startswith("fallback:")


def test_missing_usage_object_is_priced_as_zero_not_crash():
    record = llm_call_cost("gpt-5-mini", None, "extract")
    assert record["cost_usd"] == 0.0
    assert record["usage_reported"] is False


def test_compiler_records_usage_even_when_parsing_fails():
    class Boom:
        pass

    response = SimpleNamespace(output_parsed=None, usage=fake_usage(1_000, 500))
    with patch("ielts_short.ai.OpenAI") as client:
        client.return_value.responses.parse.return_value = response
        compiler = AICompiler("gpt-5-mini", "sk-test-key")
        try:
            compiler._parse(Boom, "instructions", [], "storyboard")
        except RuntimeError:
            pass
        drained = compiler.drain_usage()
    assert len(drained) == 1 and drained[0]["cost_usd"] > 0
    assert compiler.drain_usage() == []   # drain resets


def test_shared_source_cost_is_amortized_so_per_candidate_costs_sum_to_the_truth():
    shared = [llm_call_cost("gpt-5-mini", fake_usage(9_000, 3_000), "extract"),
              llm_call_cost("gpt-5-mini", fake_usage(4_000, 2_000), "lesson")]
    own = [llm_call_cost("gpt-5-mini", fake_usage(2_000, 1_500), "storyboard")]
    variants = 3
    per_candidate = attributed_llm_usage(shared, own, variants)
    true_total = merge_llm(shared)["cost_usd"] + variants * merge_llm(own)["cost_usd"]
    # Amortized values are rounded for reporting, so they reconstruct the true
    # total to well below a cent rather than bit-exactly. cost.json's headline
    # totals come from the stage accumulator, never from summing these.
    assert abs(per_candidate["cost_usd"] * variants - true_total) < 1e-6
    assert per_candidate["shared_across_variants"] == variants


class FakeCompiler:
    """Mimics AICompiler's billing surface without touching the network."""

    def __init__(self, *_args, **_kwargs):
        self.usage_log = []

    def drain_usage(self):
        records, self.usage_log = self.usage_log, []
        return records

    def extract(self, note):
        from ielts_short.ai import demo_compile
        extraction, self._lesson, self._storyboard = demo_compile(note, 0)
        self.usage_log.append(llm_call_cost("gpt-5-mini", fake_usage(8_000, 1_000), "extract"))
        return extraction

    def lesson(self, extraction):
        self.usage_log.append(llm_call_cost("gpt-5-mini", fake_usage(3_000, 2_000), "lesson"))
        return self._lesson

    def storyboard(self, lesson, strategy):
        self.usage_log.append(llm_call_cost("gpt-5-mini", fake_usage(2_000, 1_800), "storyboard"))
        return self._storyboard


def _write_source(tmp_path):
    source = tmp_path / "ideas.text"
    source.write_text(
        "Develop one IELTS writing argument with a cause and consequence.\n\n"
        "Use one precise example to support an IELTS paragraph.",
        encoding="utf-8",
    )
    return source


def test_stage_one_reports_nonzero_llm_cost_and_per_source_breakdown(tmp_path):
    ideas_root = tmp_path / "01_ideas"
    with patch("ielts_short.stages.idea_generator.AICompiler", FakeCompiler), \
         patch("ielts_short.stages.idea_generator.ai_available", lambda _key: True):
        ideas = generate_ideas(_write_source(tmp_path), ideas_root, "openai", "gpt-5-mini",
                               target_ideas=2, cache=False, variants_per_idea=2,
                               strategies=["single_fix_deep", "two_fix_rapid"])

    llm = ideas["usage"]["llm"]
    assert llm["calls"] == 2 * (2 + 2)          # 2 sources x (extract + lesson + 2 storyboards)
    assert llm["cost_usd"] > 0                   # the bug this replaces reported 0.0
    assert set(llm["by_operation"]) == {"extract", "lesson", "storyboard"}
    assert len(ideas["usage"]["by_source"]) == 2

    # Per-candidate amortized costs must reconstruct the stage total exactly.
    per_candidate = [json.loads(path.read_text())["usage"]["llm"]["cost_usd"]
                     for path in ideas_root.glob("video_*/video.json")]
    assert len(per_candidate) == 4
    assert abs(sum(per_candidate) - llm["cost_usd"]) < 1e-6


def test_renderer_carries_stage_one_llm_cost_into_cost_json(tmp_path):
    ideas_root = tmp_path / "01_ideas"
    optimized_root = tmp_path / "02_optimized"
    rendered_root = tmp_path / "03_rendered"

    with patch("ielts_short.stages.idea_generator.AICompiler", FakeCompiler), \
         patch("ielts_short.stages.idea_generator.ai_available", lambda _key: True):
        ideas = generate_ideas(_write_source(tmp_path), ideas_root, "openai", "gpt-5-mini",
                               target_ideas=2, cache=False, variants_per_idea=2,
                               strategies=["single_fix_deep", "two_fix_rapid"])
    optimized = optimize_and_rank(ideas_root, optimized_root, top_n=1)

    def fake_render_variants(storyboard, hook_variants, item_dir, *args):
        infos = []
        for variant in hook_variants:
            final = item_dir / f"variant_{variant['archetype']}" / "final.mp4"
            final.parent.mkdir(parents=True, exist_ok=True)
            final.write_bytes(b"video")
            infos.append({"id": variant["archetype"], "archetype": variant["archetype"],
                          "hook_narration": variant["narration"],
                          "onscreen_hook": variant.get("onscreen_hook", ""),
                          "file": str(final.relative_to(item_dir)), "duration_s": 24.0})
        usage = {"characters": 300, "estimated_cost_usd": 0.015,
                 "maximum_non_narration_seconds": .35,
                 "request_details": [{"characters": 300, "provider_character_cost": 75,
                                      "estimated_cost_usd": 0.015, "elapsed_seconds": 0.5,
                                      "provider": "elevenlabs"}]}
        return usage, infos

    with patch("ielts_short.stages.renderer.render_hook_variants", fake_render_variants), \
         patch("ielts_short.stages.renderer.inspect_video", lambda *_: QAReport(status="pass", checks={})):
        rendered = render_ranked(optimized_root, rendered_root, "voice", "model", 1.0)

    record = json.loads(next(rendered_root.glob("video_*/video.json")).read_text())
    assert record["usage"]["llm"]["cost_usd"] > 0     # was hardcoded to 0.0
    assert record["usage"]["qa"]["cost_usd"] == 0.0
    assert record["usage"]["total_cost_usd"] > 0

    config = SimpleNamespace(
        openai=SimpleNamespace(model="gpt-5-mini"),
        elevenlabs=SimpleNamespace(model="eleven_flash_v2_5",
                                   flash_cost_per_1000_characters_usd=0.05,
                                   standard_cost_per_1000_characters_usd=0.10),
    )
    report = build_cost_report(config, {"mode": "openai"}, ideas, optimized, rendered)
    totals = report["totals"]
    assert totals["llm_cost_usd"] == round(ideas["usage"]["llm"]["cost_usd"], 6)
    assert totals["tts_cost_usd"] == 0.015
    assert totals["qa_cost_usd"] == 0.0
    assert totals["total_cost_usd"] == round(totals["llm_cost_usd"] + totals["tts_cost_usd"], 6)
    # 4 candidates compiled, 1 rendered: the other 3 still cost money.
    assert report["discarded_candidates"]["count"] == 3
    assert report["discarded_candidates"]["llm_cost_usd"] > 0
    assert report["stages"]["optimizer"]["cost_usd"] == 0.0
    assert report["stages"]["qa"]["variants_inspected"] == 3


def test_tts_totals_expose_provider_reported_cost_alongside_the_estimate():
    details = [{"characters": 100, "provider_character_cost": 25, "estimated_cost_usd": 0.005,
                "elapsed_seconds": 0.4, "provider": "elevenlabs"}]
    totals = tts_totals(details)
    assert totals["estimated_cost_usd"] == 0.005
    assert totals["provider_reported_cost_usd"] == 0.00125
    assert totals["requests"] == 1
