import shutil

import pytest
from PIL import Image, ImageChops, ImageStat


def _chromium_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return False
    try:
        with sync_playwright() as p:
            return bool(p.chromium.executable_path)
    except Exception:
        return False


needs_browser = pytest.mark.skipif(
    not shutil.which("ffmpeg") or not _chromium_available(),
    reason="requires ffmpeg and playwright chromium",
)


@needs_browser
def test_hook_scene_frames_move_and_start_visible(tmp_path):
    from ielts_short.webrender import WebRenderer, scene_meta

    weak = "Technology helps students learn better."
    scene = {
        "id": "s1", "type": "hook_payoff", "duration": 2.5,
        "narration": "This one edit takes this sentence from Band 6 to Band 7.",
        "paragraph": weak, "strikethrough_text": weak,
        "corrected_text": "Recorded lectures let students replay difficult explanations.",
        "band_chip": "Band 6 → 7", "onscreen_hook": "One edit: Band 6 → 7",
        "archetype": "direct_value",
    }
    meta = scene_meta(2.5, [{"text": scene["narration"], "start": 0, "end": 2.5}], 0.0, 24.0)
    frames = {}
    with WebRenderer() as renderer:
        for t in (0.0, 1.0, 2.0):
            path = tmp_path / f"t{t}.png"
            renderer.capture_frame(scene, meta, t, path)
            frames[t] = Image.open(path)

    # frame 0 is not blank: the weak sentence is already on screen
    assert ImageStat.Stat(frames[0.0].convert("L")).stddev[0] > 5
    # frames differ pairwise: the scene animates
    times = list(frames)
    for a, b in zip(times, times[1:]):
        diff = ImageStat.Stat(ImageChops.difference(frames[a].convert("L"), frames[b].convert("L"))).rms[0]
        assert diff > 0.5, f"frames at {a}s and {b}s look identical"
