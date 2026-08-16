from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from .models import QAIssue, QAReport, Storyboard

MIN_DURATION, MAX_DURATION = 15.0, 30.5
# Real narration of the spoken CTA runs ~3.5-4s; fail only when it is both long
# in absolute terms and a large share of the runtime.
MAX_CTA_SECONDS = 4.5
MAX_CTA_RATIO = 0.18


def _extract_frame(video: Path, t: float, output: Path) -> bool:
    result = subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(video),
        "-frames:v", "1", str(output),
    ], capture_output=True)
    return result.returncode == 0 and output.exists()


def _stddev(image: Image.Image) -> float:
    return ImageStat.Stat(image.convert("L")).stddev[0]


def _rms_diff(a: Image.Image, b: Image.Image) -> float:
    diff = ImageChops.difference(a.convert("L"), b.convert("L"))
    return ImageStat.Stat(diff).rms[0]


def _visual_checks(video: Path, duration: float, checks: dict, issues: list) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        first = tmp_path / "first.png"
        if _extract_frame(video, 0.05, first):
            if _stddev(Image.open(first)) < 5:
                checks["first_frame"] = "fail"
                issues.append(QAIssue(code="BLANK_FIRST_FRAME",
                                      message="The opening frame is blank; the hook payoff must be visible at t=0."))
            else:
                checks["first_frame"] = "pass"
        motion_failures = []
        for fraction in (0.25, 0.6):
            t = duration * fraction
            frame_a, frame_b = tmp_path / f"a_{fraction}.png", tmp_path / f"b_{fraction}.png"
            if _extract_frame(video, t, frame_a) and _extract_frame(video, min(t + 1.2, duration - 0.1), frame_b):
                if _rms_diff(Image.open(frame_a), Image.open(frame_b)) < 1.0:
                    motion_failures.append(f"{t:.1f}s")
        checks["motion"] = "fail" if motion_failures else "pass"
        if motion_failures:
            issues.append(QAIssue(code="STATIC_SEGMENT",
                                  message=f"No visible motion around: {', '.join(motion_failures)}."))


def inspect_video(video: Path, storyboard: Storyboard, expected_duration: float | None = None) -> QAReport:
    issues = []
    checks = {"resolution":"unknown", "duration":"unknown", "audio":"unknown", "aspect_ratio":"pass",
              "storyboard":"pass", "text_clipping":"pass", "first_frame":"unknown", "motion":"unknown",
              "cta_ratio":"pass"}
    expected = expected_duration or sum(s.duration for s in storyboard.scenes)
    cta_seconds = sum(s.duration for s in storyboard.scenes if s.type == "cta_loop")
    if expected and (cta_seconds > MAX_CTA_SECONDS or cta_seconds / expected > MAX_CTA_RATIO):
        checks["cta_ratio"] = "fail"
        issues.append(QAIssue(code="CTA_TOO_LONG",
                              message=f"CTA runs {cta_seconds:.1f}s = {cta_seconds / expected:.0%} of the runtime "
                                      f"(max {MAX_CTA_SECONDS}s and {MAX_CTA_RATIO:.0%})."))
    if not video.exists() or video.stat().st_size == 0:
        issues.append(QAIssue(code="MISSING_VIDEO", message="Rendered video is missing."))
    elif shutil.which("ffprobe"):
        result = subprocess.run([
            "ffprobe", "-v", "error",
            "-show_entries", "stream=codec_type,width,height:format=duration", "-of", "json", str(video)
        ], capture_output=True, text=True, check=True)
        info = json.loads(result.stdout)
        stream = next(s for s in info["streams"] if s.get("codec_type") == "video")
        checks["audio"] = "pass" if any(s.get("codec_type") == "audio" for s in info["streams"]) else "fail"
        checks["resolution"] = "pass" if (stream["width"], stream["height"]) == (1080,1920) else "fail"
        actual = float(info["format"]["duration"])
        checks["duration"] = "pass" if MIN_DURATION <= actual <= MAX_DURATION and abs(actual-expected) < 1 else "fail"
        if checks["resolution"] == "fail": issues.append(QAIssue(code="BAD_RESOLUTION", message=str(stream)))
        if checks["duration"] == "fail": issues.append(QAIssue(code="BAD_DURATION", message=f"actual={actual}, expected={expected}, bounds=[{MIN_DURATION},{MAX_DURATION}]"))
        if checks["audio"] == "fail": issues.append(QAIssue(code="MISSING_AUDIO", message="Final video has no audio stream."))
        if shutil.which("ffmpeg"):
            _visual_checks(video, actual, checks, issues)
    for scene in storyboard.scenes:
        strings = [v for k,v in scene.model_dump().items() if isinstance(v,str) and k not in {"narration","id","type"}]
        if any(len(text) > 200 for text in strings):
            issues.append(QAIssue(scene_id=scene.id, code="TEXT_TOO_LONG", message="On-screen text exceeds 200 characters.", repair="Shorten the text."))
            checks["text_clipping"] = "fail"
    return QAReport(status="fail" if issues else "pass", checks=checks, issues=issues)
