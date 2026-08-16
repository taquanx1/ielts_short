#!/usr/bin/env python3
"""Render any scene JSON to PNG frames for visual iteration.

Usage:
  python scripts/preview_scene.py                       # demo lesson, every scene
  python scripts/preview_scene.py --scene scene.json    # one scene file
  python scripts/preview_scene.py --out /tmp/preview
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ielts_short.ai import demo_compile  # noqa: E402
from ielts_short.models import SourceNote  # noqa: E402
from ielts_short.webrender import WebRenderer, scene_meta  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene", type=Path, help="Path to one scene JSON file")
    parser.add_argument("--out", type=Path, default=Path("outputs/preview"))
    parser.add_argument("--times", default="0,0.5,1.0,1.6,2.4,3.5,5.0")
    args = parser.parse_args()

    if args.scene:
        scenes = [json.loads(args.scene.read_text(encoding="utf-8"))]
    else:
        note = SourceNote(source_id="preview", title="IELTS writing", tags=["写作"])
        _, _, storyboard = demo_compile(note, 2)
        scenes = [scene.model_dump(mode="json") for scene in storyboard.scenes]

    times = [float(x) for x in args.times.split(",")]
    args.out.mkdir(parents=True, exist_ok=True)
    with WebRenderer() as renderer:
        for scene in scenes:
            duration = float(scene.get("duration", 5))
            captions = [{"text": scene.get("narration", ""), "start": 0, "end": duration}]
            loop_hook = scenes[0] if scene["type"] == "cta_loop" and scenes[0]["type"] == "hook_payoff" else None
            meta = scene_meta(duration, captions, 0.0, duration, loop_hook)
            for t in times:
                if t > duration:
                    continue
                out = args.out / f"{scene['id']}_{scene['type']}_t{t:.1f}.png"
                renderer.capture_frame(scene, meta, t, out)
                print(out)


if __name__ == "__main__":
    main()
