# Architecture and status

```text
XHS JSONL → normalize/cache → multimodal extraction → lesson → storyboard
                                                        ↓
                         deterministic layout → FFmpeg → deterministic QA
```

## Implemented in v0.1

- JSONL file/directory ingestion and nested comment normalization
- image caching with local provenance
- writing-suitability gate
- strict Pydantic contracts for extraction, lesson, scenes, and QA
- OpenAI Responses structured-output path with image inputs
- no-key demo path
- six fixed semantic visual primitives
- 9:16 1080×1920 FFmpeg rendering
- local English narration, audio muxing, and approximate word timestamps
- resolution, duration, schema, and text-length checks
- per-note artifacts and manifest

## Production follow-ups

1. Add speech generation and word timestamps; make audio determine each scene duration.
2. Extract scene keyframes and add multimodal content/layout criticism.
3. Implement bounded, scene-only repair (maximum two rounds) and scene replacement.
4. Add true SVG/React/Remotion animation once the primitive grammar is validated.
5. Add SQLite failure memory and retrieve component-specific fixes before layout.
6. Version and expand the reviewed IELTS grounding corpus.
7. Add avatar hook/CTA with an automatic kinetic-text fallback.

The generative/deterministic boundary is intentional: AI selects the lesson and semantic visual
grammar; renderer code controls pixels and validates the resulting artifact.
