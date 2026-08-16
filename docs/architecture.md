# Architecture and status

```text
STAGE 1 — IDEA GENERATOR
JSONL / .txt / .text → normalize → LLM lesson + 3 hook archetypes → 3 structural strategies → N × video.json

STAGE 2 — OPTIMIZER
N × video.json → critics (hook, pacing, cognitive, motion, narrative) → mutations → tournaments → top-N video.json

STAGE 3 — RENDERER
top-N video.json → ElevenLabs (or offline silence) → HTML/Playwright 30fps frame capture → FFmpeg
→ QA (duration ≤30s, motion, first frame, CTA ratio) → variant_{a,b,c}/final.mp4 + manifest.json
```

## Implemented in v0.2 (retention rebuild)

- **DearKiwi annotation-UI scene grammar**: `hook_payoff → essay_annotate → fix_reveal ×1–2 →
  summary_payoff → cta_loop`; colored numbered underlines, examiner-note cards with red
  strikethrough → green correction, ALSO ACCEPTED boxes
- **≤30s hard cap** enforced in three places: `models.Storyboard` (15–30s total, ≤7s/scene,
  3–8 scenes), the pacing critic (penalty past 28s), and `qa.inspect_video` (15–30.5s)
- **Payoff-first hook**: the weak sentence is on screen at frame 0; strikethrough + green fix
  complete within ~1.5s; spoken hook ≤12 words
- **3 hook-variant videos per lesson** (direct_value / curiosity_gap / contrarian) with shared
  body-scene renders; `manifest.json` maps archetype → file for 3s-retention A/B testing
- **HTML/Playwright renderer** (`ielts_short/webrender/`): deterministic `renderFrame(t)`,
  constant micro-motion (sweeps, type-on, cursor bezier, count-ups, idle zoom), burned-in
  captions, open-loop banner, and a loop-cut ending that replays the hook frame for rewatches
- **Motion critic + QA motion checks**: no predicted static stretch over 2.5s; rendered videos
  are probed for frame-to-frame change and a non-blank first frame
- offline TTS fallback (`IELTS_TTS_OFFLINE=1` or missing key → paced silence), so the full
  pipeline runs and is testable without any API keys
- independent `ideas`, `optimize`, `render`, and end-to-end `run` commands; stable `video.json`
  contract; global ranking before any TTS/render expense; per-video usage artifacts

## Production follow-ups

1. Extract scene keyframes and add multimodal content/layout criticism.
2. Implement bounded, scene-only repair (maximum two rounds) and scene replacement.
3. Calibrate the retention proxy against real TikTok analytics from the variant manifests.
4. Add SQLite failure memory and retrieve component-specific fixes before layout.
5. Version and expand the reviewed IELTS grounding corpus.
6. Add avatar hook/CTA with an automatic kinetic-text fallback.

The generative/deterministic boundary is intentional: AI selects the lesson and semantic visual
grammar; renderer code controls pixels and validates the resulting artifact.
