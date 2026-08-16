# IELTS Short Compiler v0.2

A three-stage compiler that turns JSONL or text IELTS-writing ideas into
original **20–28 second** (hard cap 30s) vertical English micro-lessons, styled as the
DearKiwi essay-marking product: a student paragraph with colored numbered underlines and an
animated examiner-notes panel (red strikethrough → green correction). Each lesson ships as
**three hook variants** (direct-value / curiosity-gap / contrarian) for 3-second-retention
A/B testing, plus a `manifest.json` describing them. Source images and learner comments are
inputs to understanding; comments are never treated as factual evidence.

The current MVP has two modes:

- `openai`: multimodal extraction, grounded lesson planning, and semantic storyboarding through structured outputs.
- `demo`: a no-key deterministic lesson used to exercise the complete normalization → storyboard → render → QA pipeline locally.
- `auto` (default): OpenAI mode when `OPENAI_API_KEY` exists, otherwise demo mode.

Rendering uses HTML/CSS scene templates (`ielts_short/webrender/`) captured frame-by-frame at
30fps with Playwright headless Chromium and encoded by FFmpeg at 1080×1920. Every scene keeps
constant micro-motion — strikethrough sweeps, type-on corrections, cursor movement, count-ups,
and a slow page zoom — so no frame is static longer than ~2.5 seconds. English narration uses
ElevenLabs (set `IELTS_TTS_OFFLINE=1` or run without a key for a silent, correctly paced
offline render) and emits approximate word timestamps plus request-level usage/cost metadata.
The video ends with a hard loop-cut: the last frames replay the hook's opening frame so the
video loops seamlessly for rewatches.

Narration defaults to `1.07` speed. Scenes end at most 0.35s after their speech does, and every
narrated scene includes burned-in captions. The pace can be changed with `--speech-speed`
between `0.7` and `1.2`.

## Quick start

Requirements: Python 3.9+, FFmpeg, Playwright (`pip install playwright && playwright install
chromium`), and optionally an OpenAI API key.

Copy `config.example.yaml` to the ignored local `config.yaml`. Edit it to change input/output paths, mode,
OpenAI model, ElevenLabs voice ID, narration settings, batch size, and image caching. API keys are
not stored in YAML; the config names the environment variables from which they are read.

Configuration is grouped by ownership:

- `idea_generator`: source/output paths, language, mode, source-idea count, structural variants, limits, offsets and image caching
- `retention_optimizer`: input/output paths, top-N, evolutionary rounds and population size
- `renderer`: ranked input path, final output path and language
- `openai` and `elevenlabs`: provider-specific model, voice and synthesis settings

Run all three stages. Stage 1 can generate more ideas than Stage 2 passes to rendering:

```bash
python generate.py run \
  --input ./data/xhs/ielts_band6_to_7_top20_tips.jsonl \
  --mode demo \
  --ideas 10 \
  --variants-per-idea 3 \
  --top-n 3 \
  --output ./outputs/my_batch
```

Run stages independently:

```bash
# 1. JSONL/text → multiple candidate video.json files
python generate.py ideas --input ./ideas.text --output ./workspace/01_ideas --mode openai --ideas 20 --variants-per-idea 4

# 2. Analyze all candidates, rank globally, and retain only top 5
python generate.py optimize --input ./workspace/01_ideas --output ./workspace/02_optimized --top-n 5

# 3. Narrate, render, QA, and export final.mp4 for those 5 winners
python generate.py render --input ./workspace/02_optimized --output ./workspace/03_rendered
```

Only notes that clearly concern IELTS writing become candidates. To use multimodal source understanding:

```bash
export OPENAI_API_KEY="..."
export ELEVENLABS_API_KEY="..."
python generate.py run --input ./data/xhs --mode openai --model gpt-5-mini --ideas 20 --top-n 5
```

To use a different configuration file, run `python generate.py --config ./my-config.yaml`.
Command-line options remain available as one-run overrides.

End-to-end workspace:

```text
outputs/my_batch/
  01_ideas/video_<...>/video.json
  02_optimized/
    ranking.json
    rank_001_<id>/video.json
    rank_002_<id>/video.json
  03_rendered/video_<...>/
    video.json
    manifest.json          # hook archetype ↔ file map for A/B analytics
    scenes/
    audio/
    variant_direct_value/final.mp4
    variant_curiosity_gap/final.mp4
    variant_contrarian/final.mp4
```

Each stage communicates through `video.json`. The optimizer ranks candidates across the whole
batch and writes only top-N winners to `02_optimized`. Retention estimates are explicitly
uncalibrated proxies. The renderer never sees filtered-out candidates.

Stage 1 deliberately creates structural diversity. With `ideas: 10` and
`variants_per_idea: 3`, it emits 30 candidates using the single-fix-deep, two-fix-rapid, and
payoff-first-reveal strategies over a fixed annotation grammar
(`hook_payoff → essay_annotate → fix_reveal → summary_payoff → cta_loop`). Candidate
storyboards contain 3–8 scenes of at most 7 seconds each with a planned total of 15–30
seconds; final timing remains narration-driven in Stage 3. Body scenes are rendered once and
shared across the three hook-variant videos — only the hook scene and the loop-cut CTA are
re-rendered per variant.

Preview any scene's animation frames without a full render:

```bash
python scripts/preview_scene.py --out outputs/preview
```

Each successful render always receives a new directory. Existing videos are never overwritten,
and source images are cached under that video's own `assets/source_images/` directory.

Summarise measured wall time and API usage after a batch:

```bash
python scripts/report_usage.py outputs/my_batch/03_rendered
```

## Safety and provenance

- The original URL, input file, engagement, selected comments, and cached image paths are retained.
- The model must mark whether a note is suitable for IELTS writing.
- Band-score guarantees and similar claims are blocked by the grounding layer.
- IELTS examples and the explanation language are English in v0.1.
- API responses are validated against Pydantic contracts before rendering.

## Development

```bash
python -m pip install -e '.[dev]'
pytest
```

See `docs/architecture.md` for the implemented boundary and remaining production milestones.
