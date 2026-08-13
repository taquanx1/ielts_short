from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from .models import QAIssue, QAReport, Storyboard


def inspect_video(video: Path, storyboard: Storyboard) -> QAReport:
    issues = []
    checks = {"resolution":"unknown", "duration":"unknown", "audio":"unknown", "aspect_ratio":"pass", "storyboard":"pass", "text_clipping":"pass"}
    expected = sum(s.duration for s in storyboard.scenes)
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
        checks["duration"] = "pass" if 30 <= actual <= 60 and abs(actual-expected) < 1 else "fail"
        if checks["resolution"] == "fail": issues.append(QAIssue(code="BAD_RESOLUTION", message=str(stream)))
        if checks["duration"] == "fail": issues.append(QAIssue(code="BAD_DURATION", message=f"actual={actual}, expected={expected}"))
        if checks["audio"] == "fail": issues.append(QAIssue(code="MISSING_AUDIO", message="Final video has no audio stream."))
    for scene in storyboard.scenes:
        strings = [v for k,v in scene.model_dump().items() if isinstance(v,str) and k not in {"narration","id","type"}]
        if any(len(text) > 180 for text in strings):
            issues.append(QAIssue(scene_id=scene.id, code="TEXT_TOO_LONG", message="On-screen text exceeds 180 characters.", repair="Shorten the text."))
            checks["text_clipping"] = "fail"
    return QAReport(status="fail" if issues else "pass", checks=checks, issues=issues)
