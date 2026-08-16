# IELTS Short Compiler — Complete Agent Handoff

Last updated: 2026-08-13 (Asia/Singapore)

This document is the primary context handoff for a clean AI-agent session. Read it before changing the project. It describes the product goal, decisions made with the user, current implementation, operational commands, generated artifacts, known limitations, and safe next steps.

## 1. Repository identity

- Repository root: `/Users/taquanx1/agent/aug/ielts_short`
- Git branch: `master`
- Current implementation commit at the time of this handoff: `de9d1ac`
- Python import package: `ielts_short/`
- The apparent `ielts_short/ielts_short` nesting is intentional: the outer directory is the repository; the inner directory is the installable Python package.
- Main entry point: `generate.py`
- Python requirement: 3.9+
- System requirement: FFmpeg/ffprobe
- Output language in this MVP: English only (`--language en`)

Do not assume the working tree is clean. At handoff time, `RUNNING.md` and `data/schema/` are user-owned untracked content. This `context.md` is also newly created. Preserve unrelated and untracked work; do not commit, delete, or rewrite it unless the user asks.

## 2. Product goal

The product is a local, deterministic, agentic educational-video compiler. It converts suitable Xiaohongshu (XHS) notes about IELTS writing into original 30–60 second vertical micro-lessons for TikTok, Xiaohongshu, Instagram Reels, and YouTube Shorts.

The conceptual pipeline is:

```text
XHS JSONL + source photos + comments
    -> source normalization and understanding
    -> IELTS claim grounding
    -> one-outcome lesson plan
    -> semantic storyboard
    -> ElevenLabs narration
    -> deterministic textbook-style graphics
    -> FFmpeg render
    -> deterministic QA
    -> final.mp4 + provenance and usage artifacts
```

The system must not merely translate or reproduce a source post. It should discover why the source is useful or popular, extract a teachable idea, fact-check claims against trusted IELTS guidance, and produce a new lesson.

Source roles are deliberately different:

| Input | Intended role |
| --- | --- |
| Title | Topic signal |
| Description | Source content |
| Photos | Primary teaching-content source when text is image-heavy |
| Tags | Classification |
| Comments | Learner questions and pain points, never factual evidence |
| Likes | Popularity signal |
| Saves | Usefulness/intent signal |
| Shares | Shareability signal |

The core architecture rule is: AI decides what to teach and which semantic visual grammar to use; deterministic code decides where every pixel goes.

## 3. User-facing creative requirements accumulated so far

These are current requirements, not merely historical ideas:

1. Every video uses a white background and a textbook/tutorial visual style.
2. Every video starts with a short, general, easy-to-understand, eye-catching question.
3. The hook question should vary by video. It does not need to tightly match the core example.
4. After the hook, jump quickly to the key weak example; keep the pause short.
5. Narration speed is normal (`1.0`), after previously testing slower speech.
6. Narration should read the teaching content rather than relying on silent on-screen text.
7. Content-heavy slides should stay long enough to be understood. Scene duration expands to measured narration length plus reading time.
8. All spoken content has burned-in subtitles.
9. Subtitles are short, one line at a time, displayed sentence/phrase chunk by chunk.
10. Subtitle text is large, with a semi-transparent grey panel.
11. The entire subtitle region is positioned about 10% of screen height higher than its earlier bottom placement.
12. The last CTA uses a feedback-product visual adapted from `data/schema/gemini-code-1786624381066.html`.
13. The old CTA beginning with “Save this lesson...” is replaced completely.
14. The final CTA must be spoken, not merely shown:

```text
Follow for daily IELTS tips — and practice this tip free at DearKiwi.com
```

15. The CTA page also visually promotes DearKiwi’s free IELTS writing feedback/practice.
16. Each successfully generated video receives exactly one new top-level output directory, and every artifact for that video lives inside it. Existing videos are never overwritten.
17. Batch reports should include wall time and estimated API cost per video (LLM and TTS when measurable).

Current deterministic hook questions are:

```text
Why does this sentence feel weak?
Can you find the writer’s opinion?
Is this example specific enough?
Do these ideas really connect?
What’s wrong with this conclusion?
Is this paragraph trying too much?
Is this claim too strong?
Did you answer the whole question?
```

## 4. Current implementation versus original target

The original engineering plan proposed Python orchestration, Pydantic contracts, React/TypeScript/SVG, graph layout, Remotion, FFmpeg, multimodal VLM inspection, and localized repair.

The runnable MVP is intentionally smaller:

- Python orchestrates the full pipeline.
- Pydantic defines contracts.
- Pillow renders deterministic 1080×1920 textbook-style frames.
- FFmpeg creates scene clips and final video.
- ElevenLabs creates narration.
- OpenAI structured outputs are available for extraction, lesson planning, and storyboarding.
- Demo mode supplies deterministic lessons without OpenAI calls.
- QA uses ffprobe and deterministic metadata checks.

React, Remotion, ELK/Dagre, avatar generation, actual VLM frame criticism, automatic localized repair loops, sophisticated motion graphics, and cross-task retrieval memory are not implemented. Do not describe them as current features.

Most scenes are static textbook pages paired with narration and timed caption overlays. The current product is a reliable code-generated instructional slideshow/video, not a general generative-video system.

## 5. Repository map

```text
.
├── generate.py                         # Thin CLI entry point
├── pyproject.toml                      # Package metadata and dependencies
├── README.md                           # Short product and setup guide
├── RUNNING.md                          # User-facing run commands (untracked at handoff)
├── context.md                          # This complete agent handoff
├── ielts_short/
│   ├── __init__.py
│   ├── cli.py                          # Arguments and top-level batch invocation
│   ├── pipeline.py                     # Per-note orchestration and artifact writing
│   ├── source.py                       # JSONL discovery, XHS normalization, image cache
│   ├── models.py                       # Pydantic contracts
│   ├── ai.py                           # OpenAI compiler and deterministic demo lessons
│   ├── knowledge.py                    # Lightweight IELTS claim grounding
│   ├── tts.py                          # ElevenLabs TTS, concatenation, timing/cost data
│   ├── render.py                       # Pillow scene/caption rendering and FFmpeg assembly
│   └── qa.py                           # ffprobe-based final QA
├── knowledge/
│   └── IELTS_Writing_Task2_Rubric.md   # Small curated grounding reference
├── data/
│   ├── xhs/
│   │   └── top_雅思写作技巧_30_20260807_150243.jsonl
│   └── schema/
│       └── gemini-code-1786624381066.html  # User-provided CTA visual reference; untracked
├── scripts/
│   └── report_usage.py                 # Batch wall-time/API-usage summary
├── tests/
│   ├── test_output_paths.py
│   └── test_pipeline.py
├── memory.jsonl                        # Reserved/simple generation memory
├── docs/
│   └── architecture.md
└── outputs/                            # Generated batches; ignored by Git
```

## 6. CLI and modes

Important CLI options:

| Option | Meaning | Default |
| --- | --- | --- |
| `--input` | A JSONL file or directory containing `*.jsonl` | `./data/xhs` |
| `--output` | Batch output directory | `./outputs` |
| `--language` | Explanation/output language | `en` only |
| `--mode` | `auto`, `openai`, or `demo` | `auto` |
| `--model` | OpenAI model for structured compilation | `gpt-5-mini` |
| `--voice-id` | ElevenLabs voice ID | environment/fallback |
| `--tts-model` | ElevenLabs model ID | `eleven_flash_v2_5` |
| `--speech-speed` | ElevenLabs speech speed, range 0.7–1.2 | `1.0` |
| `--videos` | Number of successful videos requested | mode-dependent CLI value |
| `--limit` | Limit notes processed | optional |
| `--lesson-offset` | Start at a later deterministic demo lesson | `0` |
| `--no-image-cache` | Do not download/cache source images | false |

Mode behavior:

- `demo`: deterministic lesson templates, zero LLM calls, but still uses live ElevenLabs narration and the real renderer/QA pipeline.
- `openai`: three structured OpenAI stages—multimodal extraction, grounded lesson planning, and semantic storyboard generation.
- `auto`: chooses OpenAI when `OPENAI_API_KEY` is present; otherwise uses demo mode.

For reproducible local batches, explicitly choose `--mode demo` or `--mode openai` instead of relying on `auto`.

## 7. Standard commands

Run from the repository root:

```bash
cd /Users/taquanx1/agent/aug/ielts_short
```

Set ElevenLabs credentials in the shell. Never store them in tracked files:

```bash
export ELEVENLABS_API_KEY="your_api_key"
export ELEVENLABS_VOICE_ID="ZF6FPAbjXT4488VcRRnw"
```

Generate five deterministic lesson videos:

```bash
python generate.py \
  --input ./data/xhs \
  --output ./outputs/my_batch \
  --language en \
  --mode demo \
  --videos 5 \
  --speech-speed 1.0
```

Generate one video:

```bash
python generate.py \
  --input ./data/xhs \
  --output ./outputs/my_video \
  --language en \
  --mode demo \
  --videos 1 \
  --speech-speed 1.0
```

Generate a different set of deterministic tips:

```bash
python generate.py \
  --input ./data/xhs \
  --output ./outputs/next_batch \
  --language en \
  --mode demo \
  --videos 3 \
  --lesson-offset 5 \
  --speech-speed 1.0
```

Use multimodal OpenAI compilation:

```bash
export OPENAI_API_KEY="your_api_key"
python generate.py \
  --input ./data/xhs \
  --output ./outputs/openai_batch \
  --language en \
  --mode openai \
  --model gpt-5-mini \
  --videos 5 \
  --speech-speed 1.0
```

Summarize batch timing and API usage:

```bash
python scripts/report_usage.py ./outputs/my_batch
```

Install development dependencies and run tests:

```bash
python -m pip install -e '.[dev]'
pytest
```

## 8. Input data and normalization

The current dataset is:

```text
data/xhs/top_雅思写作技巧_30_20260807_150243.jsonl
```

It contains 30 records captured in August 2026. Some early records are not IELTS-writing content, so the suitability filter matters.

`source.py` accepts either a JSONL file or a directory. For a directory, it discovers `*.jsonl`. Each line is normalized into a `SourceNote` with:

- source ID and provenance
- title and description
- tags
- source URL when available
- local/remote photo references
- recursively flattened comments and replies
- top comments sorted by likes, limited to roughly 40
- engagement values (likes, saves, comments, shares)
- input-file origin

Image caching uses HTTP downloads and stores files inside the eventual video directory under `assets/source_images/`. Image download failures should not crash the whole pipeline.

Demo suitability uses IELTS-writing keywords from titles/tags/content and filters clear speaking/reading topics. In demo mode, skipped notes normally do not leave an allocated output directory. Some README wording saying skipped notes receive artifacts may be stale; verify code behavior before changing documentation.

## 9. Structured contracts

`models.py` defines the main Pydantic objects:

- `Engagement`
- `SourceComment`
- `SourceNote`
- `VideoAngle`
- `Extraction`
- `GroundedClaim`
- `LessonPlan`
- semantic scene variants
- `Storyboard`
- `QAIssue`
- `QAReport`

Supported semantic scenes currently include:

- `TitleCard`
- `SentenceHighlight`
- `ReasoningChain` (2–4 nodes)
- `BeforeAfter`
- `Quiz` (2–3 answers)
- `CTA`

A storyboard contains 4–8 scenes and initially validates a 30–60 second duration target. Rendering can extend individual scenes to fit generated speech. QA then checks the actual final duration; be aware that mutations after initial Pydantic validation can make the final storyboard longer than the original target.

The model chooses semantic scene types and content. It must not choose raw pixel coordinates.

## 10. Lessons and storyboard behavior

The lesson planner should produce exactly one learning objective and no more than three main concepts per video. Examples remain English because the current product language is English.

Demo mode currently has eight lesson templates:

1. Developing an argument
2. Writing a clear thesis
3. Making examples specific
4. Improving paragraph cohesion
5. Writing a focused conclusion
6. Writing focused topic sentences
7. Using cautious academic language
8. Answering every part of the question

Each template includes a topic, objective, concept, hook question, weak example, strong example, reasoning chain, and quiz.

The deterministic storyboard currently uses six scenes:

1. Short question hook (`TitleCard`)
2. Weak example (`SentenceHighlight`)
3. Reasoning/teaching chain
4. Before-and-after rewrite
5. Retrieval quiz
6. Spoken DearKiwi CTA

Nominal demo durations are approximately 2, 7, 10, 11, 7, and 7 seconds, but actual scene durations expand based on narration. Hook audio receives only about 0.2 seconds of extra pause; normal scenes receive about 1 second.

In OpenAI mode, the storyboard prompt requires 4–8 scenes, a 30–60 second total, a 4–8 word short hook question, an immediate weak example, allowed semantic scene types, and the exact final CTA narration.

## 11. IELTS grounding

`knowledge.py` provides a small explicit grounding layer. It flags unsupported guarantees such as promises that a template will guarantee a particular band score. Extracted claims can be supported, unsupported, or treated cautiously.

The curated knowledge base is currently small. `knowledge/IELTS_Writing_Task2_Rubric.md` is a seed, not a comprehensive official corpus. Expanding and sourcing the grounding corpus is an important production task.

Core policy:

- Learner comments reveal demand, not truth.
- Unsupported band-score guarantees must never be taught.
- Claims about scoring should be grounded before lesson generation.

## 12. TTS and audio

`tts.py` calls ElevenLabs over HTTP:

```text
POST /v1/text-to-speech/{voice_id}
```

Current defaults/settings:

- Voice ID: `ZF6FPAbjXT4488VcRRnw` unless overridden
- Model: `eleven_flash_v2_5`
- Output format: MP3, 44.1 kHz, 128 kbps
- Speed: `1.0`
- Stability: `0.6`
- Similarity boost: `0.75`
- Style: `0.1`
- Speaker boost: enabled

The ElevenLabs API key is secret. The user previously supplied one during development; do not echo, copy, or embed it. It should be supplied only through `ELEVENLABS_API_KEY`, and rotation is advisable whenever a key has appeared in chat or logs. `.env` is Git-ignored, but shell/environment injection is preferred.

TTS metadata records request IDs, latency, character count, estimated cost, and the provider’s `character-cost` response header. The latter should be stored as provider metadata and not automatically interpreted as the literal number of billed characters.

The current TTS cost estimate uses input characters multiplied by an assumed Eleven Flash price of USD 0.05 per 1,000 characters. Pricing can change; verify current ElevenLabs pricing before using estimates for billing decisions.

Word timestamps are approximate, distributed from text and measured audio duration. They are not native ElevenLabs forced-alignment timestamps. `narration.wav` is assembled from per-scene narration, while final scene clips include any visual/read-time padding; therefore the standalone narration file may not encode all final pauses exactly.

Avatar generation is not implemented. The current pipeline does not depend on an avatar API.

## 13. Rendering and visual design

`render.py` renders at:

```text
1080 × 1920
9:16
30 fps
white textbook-style background
```

Normal lesson pages use white paper, subtle ruled/textbook visual cues, restrained color, high contrast, and semantic layouts for sentences, arrows, chains, comparisons, and quizzes.

Subtitles are rendered with Pillow as image overlays and encoded into short video segments. This replaced an ASS/libass-only approach because FFmpeg parsed the ASS subtitles in the development environment but did not reliably produce visible composites.

Current subtitle behavior:

- one visible line at a time
- content broken into short sentence/phrase chunks to fit the width
- nominal font size about 62 px, reducing only when necessary (down to about 52 px)
- centered text
- semi-transparent grey background panel
- panel approximately `x=45..1035`, `y=1378..1653`
- vertical center around `y=1515`, intentionally raised from the bottom by about 10% of screen height
- timings allocated roughly in proportion to character count over the narration duration

The final CTA scene was visually adapted from the user-provided HTML at:

```text
data/schema/gemini-code-1786624381066.html
```

Its current composition includes:

- light-grey outer background
- white browser-style card/window with top-bar dots
- green “REAL OUTPUT” badge
- “IELTS WRITING FEEDBACK” product heading
- message about improving the next IELTS paragraph
- “FREE PRACTICE” score ring
- Task Response, Coherence, Vocabulary, and Grammar progress bars
- amber “INSTANT CORRECTIONS • EXAMINER-STYLE NOTES” label
- “Follow for daily IELTS tips”
- green “Practice free at DearKiwi.com” button

The spoken narration must remain the exact CTA sentence recorded in section 3, even if shorter supporting phrases appear visually.

FFmpeg uses H.264 (`libx264`), a fast/veryfast preset, and scene concatenation to create `final.mp4`.

## 14. Output isolation and artifact contract

Each successful video gets a fresh directory named approximately:

```text
video_<sequence>_<source_id>_<UTC timestamp>/
```

No successful video should reuse or overwrite another video’s directory. All artifacts for one video belong inside that directory, including cached source assets.

Typical output:

```text
outputs/<batch>/video_001_<source_id>_<timestamp>/
├── source.json
├── extraction.json
├── lesson.json
├── storyboard.json
├── manifest.json
├── final.mp4
├── assets/
│   └── source_images/
├── audio/
│   ├── scene narration MP3 files
│   ├── narration.wav
│   ├── timestamps.json
│   └── usage.json
├── scenes/
│   ├── base scene PNGs
│   ├── caption PNGs
│   ├── caption/segment MP4s
│   ├── scene MP4s
│   ├── subtitle event JSON
│   └── ASS subtitle files where retained
└── qa/
    └── final.json
```

`manifest.json` stores provenance, topic/objective, language, duration, QA summary, render status, and usage information.

## 15. QA behavior

Current QA is deterministic and uses ffprobe. It verifies:

- output exists and is readable
- resolution is exactly 1080×1920
- aspect ratio is 9:16
- duration is within 30–60 seconds
- actual duration is close to the expected storyboard duration
- an audio stream exists
- simple static-text length constraints

It does not currently perform:

- visual OCR confirmation of every displayed sentence
- pixel-level collision or clipping detection
- VLM review of rendered frames
- narration/visual semantic alignment scoring
- subtitle-presence recognition from pixels
- automatic localized rerender/repair rounds
- a final aesthetic score

The original design limits localized repair to two rounds and then marks `needs_review`, but this loop remains a future milestone.

## 16. API usage and cost reporting

`scripts/report_usage.py` aggregates per-video wall time and recorded API usage from an output batch.

TTS cost is currently estimated from characters. Demo mode correctly reports zero LLM calls and USD 0 LLM cost.

OpenAI cost instrumentation is incomplete. The planned OpenAI compiler makes three calls per video, but token usage and actual monetary cost are not yet fully captured into manifests. Do not present `None` or a placeholder as a measured LLM cost. A future improvement should capture response input/output/cached/reasoning tokens and apply a versioned price table or report tokens without making an unstable price assumption.

The latest verified five-video batch at handoff is:

```text
outputs/simple_hooks_5/
```

All five passed QA:

| Video/tip | Approx. duration | Estimated TTS cost |
| --- | ---: | ---: |
| Developing an argument | 48.769 s | $0.02780 |
| Clear thesis | 45.837 s | $0.02810 |
| Specific examples | 45.904 s | $0.02700 |
| Paragraph cohesion | 48.984 s | $0.02750 |
| Focused conclusion | 46.836 s | $0.02825 |

Batch totals recorded during generation:

- wall time: about 173.051 seconds
- TTS characters: 2,773
- estimated TTS cost: USD 0.13865
- LLM calls/cost: 0 / USD 0 because this was demo mode

These figures are historical verification data, not guaranteed future performance or current vendor pricing.

## 17. Testing and Git hygiene

The current test suite includes three tests across:

- `tests/test_pipeline.py`
- `tests/test_output_paths.py`

Coverage includes source normalization, demo storyboard behavior, non-writing filtering, and fresh output-path allocation. The tests are useful but not sufficient for visual regression or live API behavior.

Relevant recent commits, newest first:

```text
de9d1ac Simplify video hooks...
e01397f Personalize hooks and adapt feedback CTA schema
dc0c276 Tighten question hook and speak DearKiwi CTA
b5b3812 Open with a question and raise one-line subtitles
b5048d2 Add DearKiwi subscription CTA...
3f619a2 Use sentence-level subtitles...
1157cea Restore normal narration and enlarge translucent subtitles
90f96b3 Improve pacing and subtitle coverage
ebd6583 Isolate every video in a fresh output directory
5164a7c Add textbook visuals and ElevenLabs narration
93a5873 Initial deterministic IELTS short-video compiler MVP
```

`.gitignore` excludes generated outputs, virtual environments, bytecode, pytest caches, Node modules, `.env`, cache directories, and macOS metadata. Generated videos should remain ignored unless the user explicitly wants binary artifacts versioned.

Before editing:

```bash
git status --short --branch
```

Never discard or overwrite unrelated work. In particular, preserve the user-provided CTA schema file and any generated batches.

## 18. Known gaps and documentation drift

Important limitations to communicate honestly:

1. OpenAI mode exists but has not been the basis of the latest verified batches; demo mode has.
2. LLM dollar-cost accounting is incomplete.
3. Timestamps are approximate, not forced alignment.
4. QA is metadata-based rather than visual/VLM-based.
5. There is no automatic two-round localized repair loop.
6. The knowledge base is small and needs stronger official provenance.
7. Source images are inputs in OpenAI mode, but deterministic demo lessons are templates and are not deeply derived from each specific note.
8. Rendering is Pillow/FFmpeg, not React/Remotion as envisioned in the original design.
9. Videos are mainly static educational pages with subtitle timing, not richly animated scenes.
10. `memory.jsonl` exists, but meaningful cross-task success/failure retrieval is not implemented.
11. The CTA HTML reference is a design input; the renderer recreates/adapts it in Pillow rather than embedding or recording the HTML directly.
12. README language about artifacts for skipped demo notes may not match current allocation behavior.

## 19. Safe priorities for the next agent

Unless the user asks for something else, the highest-value next production improvements are:

1. Add visual regression tests for the hook, subtitle position/wrapping, textbook pages, and CTA page.
2. Capture real OpenAI token usage and produce transparent, versioned LLM cost reporting.
3. Use real ElevenLabs alignment/timestamps if supported by the chosen endpoint.
4. Add deterministic bounding-box/safe-zone checks and subtitle visibility checks.
5. Implement rendered-frame VLM QA with structured per-scene failures.
6. Implement a maximum-two-round scene-only repair loop.
7. Expand the IELTS grounding corpus using authoritative sources and record citations/provenance.
8. Improve source-specific lesson generation and validate originality.
9. Add render caching only where it does not violate the one-new-path-per-video requirement.

When making changes, preserve these non-negotiables
(updated 2026-08-16 for the retention rebuild — the earlier 30–60s duration, white textbook
style, question-first hook, grey subtitle panel, and 1.0 narration speed are superseded):

- English output
- exactly one learning objective per video
- no unsupported band-score promises
- comments are learner signals, not evidence
- 1080×1920, 9:16, **hard cap 30 seconds** (target 20–28s)
- DearKiwi annotation-UI style (essay + colored underlines + examiner notes), constant micro-motion
- payoff-first hook: the correction is visible within the first 2 seconds, spoken hook ≤12 words
- three hook-archetype variants per lesson with a manifest for retention A/B testing
- speech at ~1.07 speed; scenes end ≤0.35s after their narration
- burned-in single-line captions (white, dark outline, near y≈1560)
- spoken exact DearKiwi CTA, ≤3 seconds, with a loop-cut back to the hook frame
- one fresh self-contained output directory per video
- final QA must pass (duration, motion, first-frame, CTA-ratio checks included)

## 20. Security notes

- Never copy API keys from chat history into code, documentation, fixtures, manifests, or commits.
- Use `ELEVENLABS_API_KEY` and `OPENAI_API_KEY` environment variables.
- The ElevenLabs voice ID is configuration, not a secret.
- Before committing documentation or logs, scan for likely secrets:

```bash
rg -n 'sk_[A-Za-z0-9_-]+|ELEVENLABS_API_KEY=.*[^.]|OPENAI_API_KEY=.*[^.]' . \
  --glob '!outputs/**' \
  --glob '!.git/**'
```

- Do not assume cost estimates are billing records. Vendor prices and plan-specific billing can change.

## 21. Definition of a successful generated video

A successful MVP video should satisfy all of the following:

```text
Suitable IELTS-writing source selected
Original one-objective lesson generated
Short varied question hook
Immediate weak/key example
English narration at speed 1.0
Teaching content read aloud
One-line timed subtitles on raised translucent panel
White textbook-style visuals
Spoken DearKiwi CTA with adapted feedback page
1080×1920 at 9:16
30–60 seconds
Audio present
No known clipping/overflow
All provenance and usage artifacts stored inside one fresh directory
Deterministic final QA passes
```

If any requirement conflicts with a newer explicit user instruction, the newer user instruction wins. Update this file after material architectural, operational, visual, or product changes so the next clean session receives accurate context.
