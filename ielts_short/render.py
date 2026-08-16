from __future__ import annotations

import math
import re
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFont

from .config import ElevenLabsConfig
from .models import Storyboard
from .tts import elevenlabs_speech
from .webrender import WebRenderer, scene_meta

WIDTH, HEIGHT, FPS = 1080, 1920, 30
# Completion rate rules: scenes end almost immediately after speech does.
MAX_NON_NARRATION_SECONDS = 0.35
FIRST_SCENE_TAIL_SECONDS = 0.1


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+|;\s+", text) if part.strip()]


# Caption geometry: the page renders captions at 54px bold inside a 1000px box;
# chunks are pre-measured here so exactly one line is ever on screen.
CAPTION_FONT_SIZE = 54
CAPTION_MAX_WIDTH = 940


def _caption_font(size: int):
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def _caption_lines(narration: str) -> list[str]:
    """Split narration into chunks that each fit a single caption line."""
    measure = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    font = _caption_font(CAPTION_FONT_SIZE)
    lines: list[str] = []
    for sentence in _sentences(narration):
        line = ""
        for word in sentence.split():
            candidate = f"{line} {word}".strip()
            if measure.textbbox((0, 0), candidate, font=font)[2] <= CAPTION_MAX_WIDTH:
                line = candidate
            else:
                if line:
                    lines.append(line)
                line = word
        if line:
            lines.append(line)
    return lines


def _caption_events(narration: str, audio_duration: float) -> list[dict]:
    """Single-line caption chunks, char-weighted across the measured speech window."""
    lines = _caption_lines(narration)
    weights = [max(len(line), 8) for line in lines]
    total_weight = sum(weights) or 1
    cursor = 0.0
    events = []
    for line, weight in zip(lines, weights):
        end = min(audio_duration, cursor + audio_duration * weight / total_weight)
        events.append({"text": line, "start": round(cursor, 3), "end": round(end, 3)})
        cursor = end
    return events


def _write_transition_sfx(path: Path, duration: float) -> None:
    """One quiet deterministic tick as the scene's first reveal lands."""
    rate = 44100
    samples = [0.0] * max(1, int(duration * rate))
    effect_length = int(0.14 * rate)
    start = int(0.2 * rate)
    for i in range(effect_length):
        target = start + i
        if target >= len(samples):
            break
        progress = i / effect_length
        envelope = math.sin(math.pi * progress) * (1 - progress)
        frequency = 900 - 520 * progress
        samples[target] += 0.07 * envelope * math.sin(2 * math.pi * frequency * i / rate)
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        pcm = bytearray()
        for sample in samples:
            value = max(-32767, min(32767, int(sample * 32767)))
            pcm.extend(value.to_bytes(2, "little", signed=True))
        audio.writeframes(bytes(pcm))


def narrated_scene_duration(audio_duration: float, scene_index: int) -> float:
    """Keep every post-narration visual tail well below one second."""
    tail = FIRST_SCENE_TAIL_SECONDS if scene_index == 0 else MAX_NON_NARRATION_SECONDS
    return audio_duration + tail


def _probe_duration(path: Path) -> float:
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, check=True,
    )
    return float(probe.stdout.strip())


def _speak(narration: str, audio: Path, voice_id: str, tts_model: str, speech_speed: float,
           tts_config: Optional[ElevenLabsConfig]) -> tuple[dict, float]:
    usage = elevenlabs_speech(narration, audio, voice_id, tts_model, speech_speed, tts_config)
    return usage, _probe_duration(audio)


def _encode_scene(renderer: WebRenderer, scene_dict: dict, meta: dict, audio: Path,
                  work_dir: Path, name: str) -> Path:
    """Capture web frames for one scene and mux its narration + reveal sfx."""
    silent = work_dir / f"{name}_silent.mp4"
    clip = work_dir / f"{name}.mp4"
    sfx = work_dir / f"{name}_sfx.wav"
    renderer.capture_scene(scene_dict, meta, work_dir / f"{name}_frames", silent)
    _write_transition_sfx(sfx, meta["duration"])
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-i", str(silent), "-i", str(audio), "-i", str(sfx),
        "-t", str(meta["duration"]),
        "-filter_complex", "[1:a][2:a]amix=inputs=2:duration=longest,apad[mixed]",
        "-map", "0:v", "-map", "[mixed]", "-c:v", "copy", "-c:a", "aac", "-shortest", str(clip),
    ], check=True)
    silent.unlink(missing_ok=True)
    return clip


def _concat(clips: list[Path], target: Path, list_path: Path) -> None:
    list_path.write_text("".join(f"file '{clip.resolve()}'\n" for clip in clips), encoding="utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                    "-i", str(list_path), "-c", "copy", str(target)], check=True)


def _aggregate_usage(tts_usage: list[dict], tts_model: str, speech_speed: float,
                     total_duration: float, subtitles: dict, timestamps: list[dict]) -> dict:
    return {
        "provider": "elevenlabs", "model": tts_model, "speed": speech_speed,
        "characters": sum(x["characters"] for x in tts_usage),
        "provider_character_cost": sum(x["provider_character_cost"] for x in tts_usage),
        "estimated_cost_usd": round(sum(x["estimated_cost_usd"] for x in tts_usage), 6),
        "elapsed_seconds": round(sum(x["elapsed_seconds"] for x in tts_usage), 3),
        "requests": len(tts_usage), "request_details": tts_usage,
        "video_duration_seconds": round(total_duration, 3),
        "maximum_non_narration_seconds": MAX_NON_NARRATION_SECONDS,
        "word_timestamps": timestamps,
        "subtitle_events": subtitles,
    }


def _word_timestamps(scenes: list, durations: list[float]) -> list[dict]:
    timestamps = []
    cursor = 0.0
    for scene, audio_duration in zip(scenes, durations):
        words = scene.narration.split()
        step = audio_duration / max(len(words), 1)
        timestamps.extend(
            {"word": word, "start": round(cursor + i * step, 3), "end": round(cursor + (i + 1) * step, 3),
             "scene_id": scene.id}
            for i, word in enumerate(words)
        )
        cursor += scene.duration
    return timestamps


def render_video(storyboard: Storyboard, output: Path, work_dir: Path, audio_dir: Path,
                 voice_id: str, tts_model: str, speech_speed: float = 1.0,
                 tts_config: Optional[ElevenLabsConfig] = None) -> dict:
    """Render one video (no hook variants) with the web renderer."""
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required but was not found")
    work_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)
    scenes = storyboard.scenes
    tts_usage, audio_paths, audio_durations = [], [], []
    for index, scene in enumerate(scenes):
        audio = audio_dir / f"{index+1:02d}.mp3"
        usage, audio_duration = _speak(scene.narration, audio, voice_id, tts_model, speech_speed, tts_config)
        tts_usage.append(usage)
        audio_paths.append(audio)
        audio_durations.append(audio_duration)
        scene.duration = narrated_scene_duration(audio_duration, index)
    total = sum(scene.duration for scene in scenes)
    hook_dict = scenes[0].model_dump(mode="json") if scenes[0].type == "hook_payoff" else None
    clips, subtitles = [], {}
    cursor = 0.0
    with WebRenderer(fps=FPS) as renderer:
        for index, scene in enumerate(scenes):
            events = _caption_events(scene.narration, audio_durations[index])
            loop_hook = hook_dict if scene.type == "cta_loop" else None
            meta = scene_meta(scene.duration, events, cursor, total, loop_hook)
            clips.append(_encode_scene(renderer, scene.model_dump(mode="json"), meta,
                                       audio_paths[index], work_dir, f"{index+1:02d}"))
            subtitles[scene.id] = events
            cursor += scene.duration
    _concat(clips, output, work_dir / "concat.txt")
    _concat_audio(audio_paths, audio_dir)
    return _aggregate_usage(tts_usage, tts_model, speech_speed, total, subtitles,
                            _word_timestamps(scenes, audio_durations))


def _concat_audio(audio_paths: list[Path], audio_dir: Path) -> None:
    audio_concat = audio_dir / "concat.txt"
    audio_concat.write_text("".join(f"file '{p.resolve()}'\n" for p in audio_paths), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                    "-i", str(audio_concat), "-c:a", "pcm_s16le", str(audio_dir / "narration.wav")], check=True)


def render_hook_variants(storyboard: Storyboard, hook_variants: list[dict], item_dir: Path,
                         voice_id: str, tts_model: str, speech_speed: float = 1.0,
                         tts_config: Optional[ElevenLabsConfig] = None) -> tuple[dict, list[dict]]:
    """Render one video per hook archetype, sharing every body-scene render.

    Body scenes (everything between the hook and the CTA) are speech-paced,
    captured, and muxed once. Per variant only the hook scene and the CTA
    scene (whose loop tail replays that variant's hook frame) are re-rendered.
    """
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required but was not found")
    if storyboard.scenes[0].type != "hook_payoff" or storyboard.scenes[-1].type != "cta_loop":
        raise ValueError("Variant rendering expects hook_payoff first and cta_loop last")
    work_dir = item_dir / "scenes"
    audio_dir = item_dir / "audio"
    work_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)

    scenes = storyboard.scenes
    body_scenes = scenes[1:-1]
    cta_scene = scenes[-1]
    tts_usage = []

    # --- speech first: body + CTA once, hook narration per variant -----------
    body_audio, body_durations = [], []
    for offset, scene in enumerate(body_scenes, start=1):
        audio = audio_dir / f"body_{offset:02d}.mp3"
        usage, duration = _speak(scene.narration, audio, voice_id, tts_model, speech_speed, tts_config)
        tts_usage.append(usage)
        body_audio.append(audio)
        body_durations.append(duration)
        scene.duration = narrated_scene_duration(duration, offset)
    cta_audio = audio_dir / "cta.mp3"
    cta_usage, cta_duration = _speak(cta_scene.narration, cta_audio, voice_id, tts_model, speech_speed, tts_config)
    tts_usage.append(cta_usage)
    cta_scene.duration = narrated_scene_duration(cta_duration, len(scenes) - 1)

    variant_hooks = []
    for variant in hook_variants:
        vid = variant["archetype"]
        hook_scene = scenes[0].model_copy(update={
            "narration": variant["narration"],
            "onscreen_hook": variant.get("onscreen_hook", scenes[0].onscreen_hook),
            "archetype": variant["archetype"],
        })
        audio = audio_dir / f"hook_{vid}.mp3"
        usage, duration = _speak(hook_scene.narration, audio, voice_id, tts_model, speech_speed, tts_config)
        tts_usage.append(usage)
        hook_scene.duration = narrated_scene_duration(duration, 0)
        variant_hooks.append({"variant": variant, "scene": hook_scene, "audio": audio, "audio_duration": duration})

    mean_hook = sum(v["scene"].duration for v in variant_hooks) / len(variant_hooks)
    body_total = sum(scene.duration for scene in body_scenes)
    approx_total = mean_hook + body_total + cta_scene.duration

    # --- capture: body clips once, hook + CTA per variant --------------------
    subtitles: dict = {}
    variant_infos: list[dict] = []
    with WebRenderer(fps=FPS) as renderer:
        body_clips = []
        cursor = mean_hook
        for offset, scene in enumerate(body_scenes, start=1):
            events = _caption_events(scene.narration, body_durations[offset - 1])
            meta = scene_meta(scene.duration, events, cursor, approx_total)
            body_clips.append(_encode_scene(renderer, scene.model_dump(mode="json"), meta,
                                            body_audio[offset - 1], work_dir, f"body_{offset:02d}"))
            subtitles[scene.id] = events
            cursor += scene.duration

        for entry in variant_hooks:
            vid = entry["variant"]["archetype"]
            hook_scene = entry["scene"]
            total = hook_scene.duration + body_total + cta_scene.duration
            hook_events = _caption_events(hook_scene.narration, entry["audio_duration"])
            hook_meta = scene_meta(hook_scene.duration, hook_events, 0.0, total)
            hook_dict = hook_scene.model_dump(mode="json")
            hook_clip = _encode_scene(renderer, hook_dict, hook_meta, entry["audio"], work_dir, f"hook_{vid}")

            cta_events = _caption_events(cta_scene.narration, cta_duration)
            cta_meta = scene_meta(cta_scene.duration, cta_events, total - cta_scene.duration, total, loop_hook=hook_dict)
            cta_clip = _encode_scene(renderer, cta_scene.model_dump(mode="json"), cta_meta,
                                     cta_audio, work_dir, f"cta_{vid}")

            final = item_dir / f"variant_{vid}" / "final.mp4"
            _concat([hook_clip, *body_clips, cta_clip], final, work_dir / f"concat_{vid}.txt")
            variant_infos.append({
                "id": vid,
                "archetype": entry["variant"]["archetype"],
                "hook_narration": entry["variant"]["narration"],
                "onscreen_hook": entry["variant"].get("onscreen_hook", ""),
                "file": str(final.relative_to(item_dir)),
                "duration_s": round(total, 3),
            })
            subtitles[f"hook_{vid}"] = hook_events
    subtitles[cta_scene.id] = _caption_events(cta_scene.narration, cta_duration)
    _concat_audio([variant_hooks[0]["audio"], *body_audio, cta_audio], audio_dir)

    # Storyboard keeps the first variant's hook timing for QA/rescoring.
    scenes[0].duration = variant_hooks[0]["scene"].duration
    total_duration = sum(scene.duration for scene in scenes)
    aggregate = _aggregate_usage(tts_usage, tts_model, speech_speed, total_duration, subtitles,
                                 _word_timestamps(scenes, [variant_hooks[0]["audio_duration"],
                                                           *body_durations, cta_duration]))
    return aggregate, variant_infos
