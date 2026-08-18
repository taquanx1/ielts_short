# Agent Handoff — IELTS Short Video Pipeline

Last updated: 2026-08-16, after the retention rebuild (v0.2). This file is the complete
picture for a future agent continuing development. It supersedes `context.md` where they
conflict (`context.md` §19 was updated but is otherwise pre-rebuild; treat it as history).

## 1. What this project is

A local three-stage compiler that turns IELTS-writing lesson data (curated JSONL, scraped
Xiaohongshu notes, or plain text) into **20–28 second vertical (1080×1920) TikTok videos**
styled as the **DearKiwi essay-marking product**: a student sentence with colored numbered
underlines, an animated "Examiner notes" card (red strikethrough → green correction →
ALSO ACCEPTED), a Band 6→7 payoff meter, and a DearKiwi.com CTA. The owner uploads these
to TikTok to drive traffic to DearKiwi.com.

## 2. Why the v0.2 rebuild happened (retention)

The v0.1 output (`video_example/20261213-2.mp4`, 45.9s) died on TikTok — most viewers
skipped within 5s. Diagnosis of that video: 4s static title announcing the topic (setup
before payoff), a 12-second motionless flowchart, ~46s total, 0.9s of dead silence per
scene, and four separate code guards that *forced* videos to be ≥30s.

2026 benchmarks that drove the redesign (sources in README/plan): completion rate is
TikTok's heaviest ranking signal; only ≲20s videos routinely reach 60–80%+ completion;
scroll decision ≈1.7s so the hook must land a complete payoff in <2s and ≤12 spoken words;
no static frame >~2.5s; open loops + a loop-cut ending drive rewatches; and systematic
**hook A/B testing against your own 3-second retention** is the single most proven method.

## 3. The locked video format (user-confirmed, do not regress)

Scene grammar, fixed order, 5–6 scenes, hard cap 30s, target 20–28s:

| Scene type | Content and animation |
|---|---|
| `hook_payoff` (≤3s) | Weak sentence visible at **frame 0**; red strikethrough sweeps 0.2–0.9s; green Band-7 rewrite types on 0.5–1.4s; "Band 6 → 7" chip pops ~1.3s. Spoken hook ≤12 words. Payoff before explanation, always. |
| `essay_annotate` (~5s) | The weak sentence with colored numbered underline(s), cursor bezier + click ripple, a dimmed "Examiner notes / Analyzing…" skeleton (fills the lower half + opens the loop), and an open-loop banner. **Narration reads the example aloud: "Weak example: {weak}".** |
| `fix_reveal` ×1–2 (~6s) | Examiner-note card springs up; strikethrough draws; green correction types on; category tag (GRAMMAR/COHESION/VOCABULARY/TASK RESPONSE); ALSO ACCEPTED box expands late. |
| `summary_payoff` (~5.5s) | Band-7 version in green; band meter counts 6.0→7.0; ✓ Specific ✓ Developed ✓ Linked pop in. **Narration: "Now the Band 7 version: {strong}".** |
| `cta_loop` (≤3s) | Product feedback card (ported from `data/schema/gemini-code-1786624381066.html`); bars animate; button pulses; final `loop_cut_seconds` (0.3s) shows **that variant's hook frame 0** so the video loops seamlessly. Narration exactly: "Follow for daily tips. Practice free at DearKiwi.com." |

Non-negotiables (all user-imposed):
- **≤30s hard cap**; examples **short and focused** (weak ≤14 words, strong ≤22 words, one sentence each) and the **voiceover reads each example aloud verbatim**.
- **Captions are always exactly one line** (pre-split in Python, nowrap + shrink in page).
- **3 hook-variant videos per lesson** (direct_value / curiosity_gap / contrarian) + `manifest.json` for retention A/B testing. Body scenes are rendered once and shared; only hook + CTA are per-variant.
- Constant micro-motion: no static interval >2.5s (idle zoom 1.00→1.03 + cursor drift always on).
- No quiz scenes. No band-score guarantees. English output. One learning objective per video.
- DearKiwi annotation-UI style (NOT the old "white textbook" style).

## 4. Architecture and data flow

```
STAGE 1 ielts_short/stages/idea_generator.py:generate_ideas
  input (.jsonl/.txt/dir) → source.normalize → SourceNote
  → ai.compile_curated_tip (jsonl with tip/weak_example/band7_example keys)
    | ai.demo_compile (anything else, keyless deterministic)
    | ai.AICompiler.extract/lesson/storyboard (openai.api_key set, mode auto/openai)
  → ai.create_storyboard_variant (strategies: single_fix_deep, two_fix_rapid, payoff_first_reveal)
  → pipeline.remove_question_scenes (strip-only, NO duration inflation)
  → 01_ideas/video_NNN_<id>_<stamp>/video.json

STAGE 2 ielts_short/stages/optimizer.py:optimize_and_rank
  → retention_optimizer.optimize_video per candidate:
     extract_features → run_critics (hook/pacing/cognitive/motion/narrative)
     → mutate (CONSERVATIVE, HOOK_ARCHETYPE_SWAP, COMPRESSION, ANNOTATION_SPLIT, CTA_COMPRESS)
     → grounding_guardian → Elo tournament
  → global ranking → 02_optimized/rank_00N_<id>/video.json + ranking.json

STAGE 3 ielts_short/stages/renderer.py:render_ranked
  → render.render_hook_variants (≥2 hook_variants + hook_payoff first + cta_loop last)
    or render.render_video (single) →
     TTS per scene (tts.elevenlabs_speech; ffprobe measures duration; duration = speech + tail)
     → webrender.WebRenderer.capture_scene (Playwright chromium, renderFrame(t) per frame, 30fps)
     → ffmpeg encode per scene → mux narration + sfx tick → concat per variant
  → qa.inspect_video per variant → 03_rendered/video_NNN_*/{variant_*/final.mp4, manifest.json, video.json}
```

Entry: `generate.py` → `ielts_short/cli.py` (`ideas|optimize|render|run`, `--config`,
overrides). Stages communicate ONLY through `video.json`
(`pipeline.candidate_document` builds the contract).

## 5. File map (what to touch for what)

- `ielts_short/models.py` — Pydantic schema. Scene types `HookPayoff`, `EssayAnnotate`
  (validates each annotation `text` is an exact substring of `paragraph`), `FixReveal`,
  `SummaryPayoff`, `CTALoop`; `HookVariant`; `Storyboard` (total 14.5–30.5s, 3–8 scenes);
  `BaseScene.duration` le=9 (headroom — see gotcha 9.1); `narration_word_count` helper
  (budget ≤78 words ≈ 28s at 1.07× speech).
- `ielts_short/ai.py` — content generation. Key pieces: `_focus_example(text, max_words)`
  (strips "Prompt:/Response:" framing, cuts at clause boundaries, strips trailing
  stopwords); `build_hook_variants(category)` (3 archetypes; contrarian foil never
  dismisses the skill being fixed); `build_annotation_storyboard(...)` (the deterministic
  5-scene builder — narrations read examples aloud); `compile_curated_tip` /
  `demo_compile` / `DEMO_LESSONS` (15 demo specs); `category_for` (criterion → grammar/
  cohesion/vocabulary/task_response); `create_storyboard_variant` + `_retime_scenes`
  (words/2.6+0.6, clamp, compress to ≤28s, scale up to ≥15.5s); LLM prompts
  `LESSON_PROMPT`, `HOOKS_PROMPT`, `STORYBOARD_PROMPT` (all updated for the new grammar);
  `CTA_NARRATION` constant.
- `ielts_short/webrender/` — the renderer's visual half:
  - `scenes.css` — DearKiwi design tokens (page #f6f7f9, ink #1f2430, --grammar #2563eb,
    --cohesion #7c3aed, --vocabulary #d97706, --task_response #0d9488, --bad #dc2626,
    --good #16a34a) and all per-scene layout. Caption: 54px bold white, dark text-shadow,
    top:1580, `white-space: nowrap`. Loop banner top:1290 (kept clear of captions).
  - `render.js` — `window.setScene(scene, meta)` builds DOM once;
    `window.renderFrame(t)` is a **pure function of t** (no rAF/Date/CSS transitions —
    screenshots are taken synchronously so only JS-computed styles animate).
    `meta = {duration, captions[], scene_start, total_duration, loop_hook?}`. The cta
    loop tail toggles a pre-built hidden `#loop-root` showing the hook at t=0.
    Caption fit: deterministic shrink loop 54→34px if scrollWidth overflows.
  - `webrender.py` — Playwright sync API, one chromium page per render run, viewport
    1080×1920 dsf=1, screenshot per frame into a temp dir → ffmpeg
    `-framerate 30 … libx264 yuv420p`.
- `ielts_short/render.py` — the renderer's orchestration half. TTS first (per scene),
  `narrated_scene_duration` = speech + 0.35s tail (0.1s for scene 0), single-line caption
  chunking (`_caption_lines` measures Arial Bold 54px against 940px with PIL — mirror of
  the page's 1000px box), `_encode_scene` (frames + amix narration + a quiet 0.14s sfx
  tick at t=0.2), `render_hook_variants` (body clips shared; hook + CTA per variant;
  manifest info returned), `render_video` (single-video fallback), usage aggregation.
- `ielts_short/tts.py` — ElevenLabs POST; accepts an env-var *name* or a literal `sk_…`
  key in config; **offline fallback**: `IELTS_TTS_OFFLINE=1` or missing key → silent mp3
  paced at words/2.8/speed (provider recorded as `offline_silence` in usage).
- `ielts_short/retention_optimizer.py` — critics/mutations. `_reveal_events(scene)`
  estimates animated state changes; motion critic penalizes
  `duration/(reveal_events+1) > 2.5s`; pacing penalizes scenes >5s and total >28s, bonus
  20–26s; hook critic: ≤12 words, ≤3s. `time_to_payoff` = hook start (hook IS payoff).
  `grounding_guardian` requires `lesson.weak_example[:80]` and `strong_example[:80]`
  (lowercased) to appear somewhere in the storyboard text and blocks score-guarantee
  regex. `CTA_COMPRESS` no longer re-adds time anywhere.
- `ielts_short/qa.py` — bounds 15–30.5s; per-variant `expected_duration` param; first
  frame at t≈0.05 must have pixel stddev >5; motion probe at 25%/60% (frame vs +1.2s RMS
  diff >1.0); CTA ≤4.5s AND ≤18% of runtime (both must be exceeded to fail — real speech
  of the CTA line runs ~3.5–4s); text fields ≤200 chars.
- `ielts_short/stages/renderer.py` — variant orchestration, `manifest.json`
  (`{lesson_slug, variants:[{id, archetype, hook_narration, onscreen_hook, file,
  duration_s}]}`), per-variant QA in `video.json.qa_per_variant`, post-render rescoring.
- `ielts_short/config.py` + `config.example.yaml` — `renderer.engine: web`,
  `max_duration_seconds: 30`, `target_duration_seconds: 26`, `hook_variants: 3`,
  `fps: 30`; `speech_speed` default **1.07**; `variants_per_idea: 3`; strategies list.
- `scripts/preview_scene.py` — renders any scene JSON (or the demo lesson) to PNGs at
  chosen t values. **Use this for all visual iteration**; it is much faster than a full
  render.
- `ielts_short/costs.py` — **all cost math lives here.** `MODEL_PRICING` (USD per 1M
  tokens; update when OpenAI changes list pricing), `pricing_for` (exact → longest-prefix
  for dated snapshots → fallback), `llm_call_cost` (cached vs uncached input priced
  separately; never raises), `attributed_llm_usage` (amortizes a source note's
  extract/lesson across its variants so per-candidate costs are additive), `tts_totals`,
  `build_cost_report` (assembles `cost.json`).
- `scripts/report_usage.py` — batch usage/cost summary (pre-rebuild, still works).
- Tests in `tests/` — 33 tests, all passing. `test_webrender_smoke.py` actually launches
  chromium (skips if unavailable); `test_costs.py` mocks OpenAI usage objects so the
  billing path is verified without spending money.

## 5a. Cost accounting (added 2026-08-17)

`generate.py run` writes `<output>/cost.json` after Stage 3. Only two things cost money:

| Source | Where priced | Notes |
|---|---|---|
| OpenAI, Stage 1 only | `costs.llm_call_cost`, called from `AICompiler._parse` | ~3 calls per source idea (`extract`, `lesson`, `storyboard`×variants), plus a conditional `hooks` call. Logged even when parsing fails — it was still billed. |
| ElevenLabs, Stage 3 only | `tts.elevenlabs_speech` | body scenes + CTA once, hook ×3 variants. |

Stage 2 and QA are local compute ($0); their wall time is reported so a slow run can be
attributed. `cost.json` totals come from **stage accumulators, not from summing rendered
videos** — with `--ideas 30 --top-n 10` the 20 discarded candidates cost real money and
appear under `discarded_candidates`.

Two things to know:
- `usage.tts.estimated_cost_usd` bills raw `len(text)`, but ElevenLabs' `character-cost`
  header reports roughly a quarter of that. Both are in `cost.json` as
  `estimated_cost_usd` and `provider_reported_cost_usd`; nothing silently picks one.
- Per-candidate `usage.llm.cost_usd` is amortized (`shared/N + own`), so it is additive but
  reconstructs the stage total only to ~1e-6, and under-reports slightly if some variants
  of a source failed. Never use it as the headline total.

## 6. How to run

```bash
# offline smoke (no keys, silent narration, full pipeline):
IELTS_TTS_OFFLINE=1 python3 generate.py run --input ./ielts_band6_to_7_top20_tips.jsonl \
  --mode demo --ideas 1 --limit 1 --top-n 1 --output ./outputs/smoke

# real run (both keys live in the gitignored config.yaml: openai.api_key + elevenlabs.api_key_env):
python3 generate.py run --input ./ielts_band6_to_7_top20_tips.jsonl --ideas 1 --limit 1 --top-n 1 --output ./outputs/batch

python3 -m pytest tests/            # all 25 should pass
python3 scripts/preview_scene.py --out outputs/preview
```

Real-TTS cost observed: **~$0.024 per lesson** (7 requests: hook ×3 + 4 shared scenes).
Render time ≈ 2–3 min per lesson on this machine.

## 7. Environment facts (this machine)

- Python **3.9** (miniforge, `/Users/taquanx1/miniforge3`) — no walrus-free constraints,
  but no `match`, no `X | Y` in runtime positions (files use
  `from __future__ import annotations`).
- Pillow 9.0, playwright 1.47 + chromium already installed (`~/Library/Caches/ms-playwright`),
  pydantic 2.12, httpx, openai 2.9, pytest installed via pip during this session. ffmpeg/ffprobe on PATH.
- macOS: caption/paragraph fonts resolve to Arial/system SF; `render.py` measures with
  Arial Bold, the page uses -apple-system — the JS shrink loop covers the difference.
- `config.yaml` is **gitignored and untracked**; it contains working literal keys for both
  providers — `openai.api_key` (added 2026-08-17) and `elevenlabs.api_key_env`. Both fields
  accept either a literal key or the name of an env var holding one
  (`config._resolve_secret`: a bare identifier is looked up in the environment, anything
  with hyphens is used verbatim). `openai.api_key` wins over `openai.api_key_env` when both
  are set. Neither key was ever committed. Never commit this file.
- Data: `ielts_band6_to_7_top20_tips.jsonl` (20 curated tips, duplicated in `data/xhs/`)
  is the main input. `data/xhs2/*.jsonl` = 30 raw scraped XHS notes (LLM mode only).
  `video_example/20261213-2.mp4` = the failed v0.1 output; `interactive_tutorial.mov` =
  the DearKiwi product UI the visuals are matched to; `data/schema/gemini-code-*.html` =
  product mockup the CTA card and design tokens were ported from.

## 8. Design decisions and their reasons (don't silently undo)

1. **HTML+Playwright over PIL** — the user explicitly chose pixel-faithfulness to the
   product UI over zero dependencies.
2. **Deterministic renderFrame(t)** — CSS transitions/rAF do NOT work with synchronous
   screenshots; every animation must be computed from `t`.
3. **TTS before frames** — scene duration is measured speech + small tail; animation
   keyframes are a mix of absolute early anchors (hook strike at 0.2s regardless) and
   fractions of duration.
4. **Body-scene sharing across variants** — hook and CTA are re-rendered per variant
   (CTA because its loop tail shows that variant's hook frame); body clips + body TTS are
   shared. Body scenes use the mean hook duration for their progress-bar meta (minor,
   accepted approximation).
5. **Examples read aloud verbatim** — user requirement matching the original video's
   narration pattern; therefore the COMPRESSION mutation only truncates
   hook_payoff/fix_reveal narrations, and NARRATION_SCREEN_DEDUPLICATION was deleted.
6. **Single-line captions pre-split in Python** — chunk timing must live in
   `subtitle_events`/`video.json`, and PIL measurement keeps chunks deterministic; the JS
   shrink is only a safety net.
7. **QA thresholds are calibrated against real renders**: CTA 4.5s/18% (real speech of
   the fixed CTA line is ~3.9s ≈ 16% of 24s), scene cap le=9 in the schema (see below).

## 9. Gotchas that already bit once

1. **Measured durations can exceed planned caps.** Rendering overwrites
   `scene.duration` with measured speech; a long narration once produced an 8.1s scene
   that made the stored storyboard fail re-validation (planned cap was 7s). Schema cap is
   now le=9 for headroom; the real control is narration length (keep any single scene's
   narration ≤ ~18 words) and the pacing critic.
8. **The Bash tool's cwd persists** across calls — a `cd` into an output dir that later
   gets deleted leaves the shell in a dead directory and everything fails with confusing
   errors. Always `cd /Users/taquanx1/agent/aug/ielts_short &&` in scripts.
3. **Guardian vs. content edits**: `grounding_guardian` searches the whole storyboard
   text for `weak_example[:80]`/`strong_example[:80]` — the lesson's stored examples MUST
   be the same focused strings used in the storyboard (both go through `_focus_example`
   in the same compile function). If you change focusing rules, change them in one place.
4. **Loop banner / caption overlap**: absolute-positioned elements near the bottom must
   stay clear of the caption line at y≈1580 (banner is at 1290; hook-line at 1250).
5. **`playwright install chromium`** is already done here but required on fresh machines;
   `pyproject.toml` lists playwright as a dependency.
6. **Offline TTS silently activates when no key is found** — check
   `usage.tts.request_details[0].provider` (`elevenlabs` vs `offline_silence`) if a
   "real" render sounds silent.
7. **test_config.py asserts literal values from `config.example.yaml`** — edit both
   together.
8. **QA motion check needs real pixels** — it extracts frames with ffmpeg; unit tests
   that fake-render must keep patching `inspect_video`.

## 10. Current state (verified 2026-08-16)

- `python3 -m pytest tests/` → 25 passed.
- Real-TTS E2E run at `outputs/e2e_20260816_v2/03_rendered/video_001_answer_every_part_of_the_prompt_*/`:
  3 variants (direct_value 26.1s, curiosity_gap ~25s, contrarian ~24s), all QA `pass`,
  single-line captions confirmed in frames, examples focused and read aloud.
- Older run `outputs/e2e_20260816/` predates the example/caption changes (its video.json
  says needs_review under the old CTA threshold) — superseded, safe to delete.
- Git branch `dev_fable5_20260816`; nothing from this rebuild committed yet. The working
  tree contains the whole v0.2 rebuild (models/ai/render/webrender/qa/optimizer/stages/
  configs/tests/docs) plus deleted old `data/xhs/top_雅思写作技巧…jsonl` from earlier work.

## 11. Backlog / next steps (in rough priority order)

1. **Feed real TikTok analytics back in**: after the user posts variants, record 3s
   retention per archetype and (a) pick the winning archetype as the default, (b) start
   calibrating `predict_retention` (currently an uncalibrated heuristic, flagged as
   `HEURISTIC_PROXY_NOT_CALIBRATED`).
2. **LLM mode E2E has not been run** (no OPENAI_API_KEY on this machine). First keyed run
   should verify: storyboard schema parse (union of new scene types), annotation spans
   are exact substrings, examples obey the ≤14/≤22 word rule, hooks come back with all
   three archetypes, and that `cost.json` reports a non-zero `llm_cost_usd` whose
   `by_operation` counts match the calls actually made (the pricing path is unit-tested
   against mocked usage objects, but the token counts themselves are unverified).
3. Post-follow-up automation: when a video pops, the research says post next-step videos
   fast — batch-render several lessons ahead (`--ideas 20 --top-n 5`).
4. Visual regression tests (screenshot hashes per scene type at fixed t) so CSS/JS edits
   can't silently break layout.
5. Real ElevenLabs word-level timestamps (current word timings are even-division
   approximations; captions use char-weighted slices).
6. VLM frame criticism + bounded scene-only repair (pre-rebuild backlog, still valid).
7. Consider 2-annotation lessons (schema and renderer support 1–3 spans; deterministic
   path currently always emits exactly 1).
8. `docs/pipeline-guide.html` still describes v0.1 — refresh or delete.

## 12. Key references

- Plan of the rebuild: `/Users/taquanx1/.claude/plans/users-taquanx1-agent-aug-ielts-short-is-rustling-peacock.md`
- Docs kept current: `README.md`, `RUNNING.md`, `docs/architecture.md`, this file.
- Historical deep context (v0.1 era, partially superseded): `context.md`.
- Agent memory (survives sessions): `~/.claude/projects/-Users-taquanx1-agent-aug-ielts-short/memory/`.
