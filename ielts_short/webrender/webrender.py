"""Playwright frame capture: scene JSON -> deterministic PNG frames -> mp4 clip."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Optional

WIDTH, HEIGHT = 1080, 1920
PAGE_URL = (Path(__file__).parent / "page.html").resolve().as_uri()


class WebRenderer:
    """One headless Chromium page reused for every scene of a render run."""

    def __init__(self, fps: int = 30):
        from playwright.sync_api import sync_playwright

        self.fps = fps
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch()
        self._page = self._browser.new_page(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=1)
        self._page.goto(PAGE_URL)

    def __enter__(self) -> "WebRenderer":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        self._browser.close()
        self._playwright.stop()

    def set_scene(self, scene: dict, meta: dict) -> None:
        self._page.evaluate("(args) => window.setScene(args.scene, args.meta)", {"scene": scene, "meta": meta})

    def capture_frame(self, scene: dict, meta: dict, t: float, output: Path) -> Path:
        self.set_scene(scene, meta)
        self._page.evaluate("(t) => window.renderFrame(t)", t)
        self._page.screenshot(path=str(output))
        return output

    def capture_scene(self, scene: dict, meta: dict, frames_dir: Path, clip: Path) -> Path:
        """Render every frame of one scene and encode a silent mp4 clip."""
        if not shutil.which("ffmpeg"):
            raise RuntimeError("ffmpeg is required but was not found")
        frames_dir.mkdir(parents=True, exist_ok=True)
        duration = float(meta["duration"])
        frame_count = max(2, round(duration * self.fps))
        self.set_scene(scene, meta)
        for index in range(frame_count):
            self._page.evaluate("(t) => window.renderFrame(t)", index / self.fps)
            self._page.screenshot(path=str(frames_dir / f"frame_{index:05d}.png"))
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error",
            "-framerate", str(self.fps), "-i", str(frames_dir / "frame_%05d.png"),
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            str(clip),
        ], check=True)
        shutil.rmtree(frames_dir, ignore_errors=True)
        return clip


def scene_meta(scene_duration: float, captions: list[dict], scene_start: float,
               total_duration: float, loop_hook: Optional[dict] = None) -> dict:
    meta = {
        "duration": round(scene_duration, 3),
        "captions": captions,
        "scene_start": round(scene_start, 3),
        "total_duration": round(total_duration, 3),
    }
    if loop_hook is not None:
        meta["loop_hook"] = loop_hook
    return meta
