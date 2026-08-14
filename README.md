# IELTS Short Compiler v0.1

A local, deterministic compiler that turns suitable Xiaohongshu IELTS-writing notes into
original 30–60 second vertical English micro-lessons. Source images and learner comments are
inputs to understanding; comments are never treated as factual evidence.

The current MVP has two modes:

- `openai`: multimodal extraction, grounded lesson planning, and semantic storyboarding through structured outputs.
- `demo`: a no-key deterministic lesson used to exercise the complete normalization → storyboard → render → QA pipeline locally.
- `auto` (default): OpenAI mode when `OPENAI_API_KEY` exists, otherwise demo mode.

Rendering is deliberately code-centric: semantic scene types are laid out as white textbook pages
by fixed Python/Pillow primitives and encoded by FFmpeg at 1080×1920. English narration uses
ElevenLabs and emits approximate word timestamps plus request-level usage/cost metadata. This keeps the first runnable slice small and
testable. Timestamp-driven animation, avatar integration, VLM frame criticism, and
localized rerendering are defined as the next milestones; the artifact contracts already leave
room for them.

Narration defaults to normal `1.0` speed. Slides expand to measured speech length
plus reading time, and every narrated scene includes burned-in subtitles. The pace can be changed
with `--speech-speed` between `0.7` and `1.2`.

## Quick start

Requirements: Python 3.9+, FFmpeg, and optionally an OpenAI API key.

Copy `config.example.yaml` to the ignored local `config.yaml`. Edit it to change input/output paths, mode,
OpenAI model, ElevenLabs voice ID, narration settings, batch size, and image caching. API keys are
not stored in YAML; the config names the environment variables from which they are read.

```bash
python generate.py --mode demo --videos 5
```

Only notes that clearly concern IELTS writing are rendered. Other notes receive `source.json` and
`extraction.json` with a skip reason. To use multimodal source understanding:

```bash
export OPENAI_API_KEY="..."
export ELEVENLABS_API_KEY="..."
python generate.py --input ./data/xhs --language en --mode openai --model gpt-5-mini
```

To use a different configuration file, run `python generate.py --config ./my-config.yaml`.
Command-line options remain available as one-run overrides.

Output per note:

```text
outputs/video_<sequence>_<note_id>_<timestamp>/
  video.json
  video.optimized.json
  optimization/
  scenes/*.png
  scenes/*.mp4
  final.mp4
```

`video.json` is the immutable candidate. The retention optimizer creates auditable generations
under `optimization/`, selects a grounded winner, and writes `video.optimized.json`; rendering and
final QA update that optimized record. Retention estimates are explicitly uncalibrated proxies.

Each successful render always receives a new directory. Existing videos are never overwritten,
and source images are cached under that video's own `assets/source_images/` directory.

Summarise measured wall time and API usage after a batch:

```bash
python scripts/report_usage.py outputs/textbook_5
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
