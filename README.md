# IELTS Short Compiler v0.1

A local, deterministic compiler that turns suitable Xiaohongshu IELTS-writing notes into
original 30–60 second vertical English micro-lessons. Source images and learner comments are
inputs to understanding; comments are never treated as factual evidence.

The current MVP has two modes:

- `openai`: multimodal extraction, grounded lesson planning, and semantic storyboarding through structured outputs.
- `demo`: a no-key deterministic lesson used to exercise the complete normalization → storyboard → render → QA pipeline locally.
- `auto` (default): OpenAI mode when `OPENAI_API_KEY` exists, otherwise demo mode.

Rendering is deliberately code-centric: semantic scene types are laid out by fixed Python/Pillow
primitives and encoded by FFmpeg at 1080×1920. Local English narration uses macOS `say` when
available (with a portable silence fallback), and emits approximate word timestamps. This keeps the first runnable slice small and
testable. OpenAI TTS, timestamp-driven animation, avatar integration, VLM frame criticism, and
localized rerendering are defined as the next milestones; the artifact contracts already leave
room for them.

## Quick start

Requirements: Python 3.9+, FFmpeg, and optionally an OpenAI API key.

```bash
python generate.py --input ./data/xhs --language en --mode demo --limit 10
```

Only notes that clearly concern IELTS writing are rendered. Other notes receive `source.json` and
`extraction.json` with a skip reason. To use multimodal source understanding:

```bash
export OPENAI_API_KEY="..."
python generate.py --input ./data/xhs --language en --mode openai --model gpt-5-mini
```

Output per note:

```text
outputs/<note_id>/
  source.json
  extraction.json
  lesson.json
  storyboard.json
  scenes/*.png
  scenes/*.mp4
  qa/final.json
  final.mp4
  manifest.json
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
