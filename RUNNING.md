# Running the pipeline

## Setup

```bash
python -m pip install -e '.[dev]'
python -m pip install playwright && playwright install chromium
cp config.example.yaml config.yaml   # config.yaml is gitignored
```

Credentials live in `config.yaml`, which is gitignored:

```yaml
openai:
  api_key: sk-proj-...           # optional; demo mode works without it
elevenlabs:
  api_key_env: sk_...            # optional; omit for silent offline renders
```

Both fields also accept the *name* of an environment variable instead of a literal key, so
`export OPENAI_API_KEY=...` with `api_key: OPENAI_API_KEY` (or an empty `api_key`) still works.

For a fully offline dry run (silent narration paced like real speech):

```bash
export IELTS_TTS_OFFLINE=1
```

## One command, all three stages

```bash
python generate.py run \
  --input ./ielts_band6_to_7_top20_tips.jsonl \
  --mode demo --ideas 1 --top-n 1 \
  --output ./outputs/test_batch
```

Output per lesson (three hook-variant videos for 3-second-retention A/B testing):

```text
outputs/test_batch/03_rendered/video_001_<slug>_<stamp>/
  manifest.json                     # archetype ↔ file ↔ hook copy
  variant_direct_value/final.mp4
  variant_curiosity_gap/final.mp4
  variant_contrarian/final.mp4
  video.json                        # QA, ranking, usage, per-variant QA
```

Upload the three variants at different times, compare their 3-second retention in TikTok
analytics, and keep the archetype that holds best — the manifest tells you which is which.

## Stages independently

```bash
python generate.py ideas    --input ./ideas.text --output ./ws/01_ideas --ideas 10
python generate.py optimize --input ./ws/01_ideas --output ./ws/02_optimized --top-n 3
python generate.py render   --input ./ws/02_optimized --output ./ws/03_rendered
```

## Iterating on the visuals

```bash
python scripts/preview_scene.py --out outputs/preview          # demo lesson, all scenes
python scripts/preview_scene.py --scene my_scene.json          # one scene JSON
```

Scene templates live in `ielts_short/webrender/` (`scenes.css` for the DearKiwi design
tokens, `render.js` for the deterministic per-frame animation).

## Guardrails

- Videos are hard-capped at 30 seconds (schema, optimizer critics, and QA all enforce it).
- QA also checks: 1080×1920, audio present, non-blank first frame, visible motion at two
  probe points, and CTA ≤ 15% of runtime.
- Tests: `python -m pytest tests/`
