from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .models import Storyboard
from .tts import elevenlabs_speech

WIDTH, HEIGHT, FPS = 1080, 1920, 30
BG = "#fffef8"
CARD = "#ffffff"
INK = "#182238"
MUTED = "#5f6b7a"
ACCENT = "#176b87"
WARN = "#c44b35"
RULE = "#d9e1e8"
SAFE_X = 76


def _font(size: int, bold: bool = False):
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    words, lines, line = text.split(), [], ""
    for word in words:
        test = f"{line} {word}".strip()
        if draw.textbbox((0, 0), test, font=font)[2] <= max_width:
            line = test
        else:
            if line: lines.append(line)
            line = word
    if line: lines.append(line)
    return lines or [""]


def _text(draw, xy, text, size=64, color=INK, bold=False, width=900, spacing=18, anchor=None):
    font = _font(size, bold)
    wrapped = "\n".join(_wrap(draw, text, font, width))
    draw.multiline_text(xy, wrapped, font=font, fill=color, spacing=spacing, anchor=anchor, align="center" if anchor else "left")


def _base(scene_no: int, total: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    image = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(image)
    for y in range(240, HEIGHT-100, 72):
        draw.line((SAFE_X, y, WIDTH-SAFE_X, y), fill="#e9eef2", width=2)
    draw.line((128, 210, 128, HEIGHT-90), fill="#efb3aa", width=3)
    draw.rounded_rectangle((SAFE_X, 115, WIDTH-SAFE_X, 128), 7, fill=RULE)
    draw.rounded_rectangle((SAFE_X, 115, SAFE_X+(WIDTH-2*SAFE_X)*scene_no/total, 128), 7, fill=ACCENT)
    _text(draw, (SAFE_X, 160), "IELTS WRITING • MICRO LESSON", 30, ACCENT, True)
    return image, draw


def _subtitle(draw: ImageDraw.ImageDraw, narration: str) -> None:
    top, bottom = 1535, 1850
    image = draw._image
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    overlay_draw = ImageDraw.Draw(overlay)
    overlay_draw.rounded_rectangle((55, top, 1025, bottom), 28, fill=(72, 78, 86, 128))
    image.paste(overlay, (0, 0), overlay)
    size = 42
    while size >= 32:
        font = _font(size, True)
        lines = _wrap(draw, narration, font, 875)
        line_height = size + 10
        if len(lines) * line_height <= bottom - top - 46:
            break
        size -= 2
    wrapped = "\n".join(lines)
    draw.multiline_text((540, (top + bottom) / 2), wrapped, font=font, fill="#ffffff",
                        spacing=12, anchor="mm", align="center")


def draw_scene(scene, index: int, total: int) -> Image.Image:
    image, draw = _base(index + 1, total)
    t = scene.type
    if t == "title_card":
        _text(draw, (WIDTH/2, 700), scene.title, 92, INK, True, 900, 25, "mm")
        _text(draw, (WIDTH/2, 1030), scene.subtitle, 48, MUTED, False, 850, 18, "mm")
    elif t == "sentence_highlight":
        _text(draw, (SAFE_X, 420), "WEAK SENTENCE", 34, WARN, True)
        draw.rounded_rectangle((SAFE_X, 500, WIDTH-SAFE_X, 1210), 42, fill=CARD, outline=RULE, width=4)
        _text(draw, (WIDTH/2, 820), scene.text, 66, INK, True, 790, 24, "mm")
        _text(draw, (WIDTH/2, 1320), f'Vague: “{scene.highlight}”', 43, WARN, True, 850, 16, "mm")
    elif t == "reasoning_chain":
        _text(draw, (SAFE_X, 300), "BUILD THE LOGIC", 54, INK, True)
        top, gap = 430, 275
        for i, node in enumerate(scene.nodes):
            y = top + i*gap
            draw.rounded_rectangle((135, y, 945, y+155), 22, fill=CARD, outline=ACCENT, width=4)
            _text(draw, (540, y+77), node, 46, INK, True, 720, 12, "mm")
            if i < len(scene.nodes)-1:
                draw.line((540, y+160, 540, y+gap-22), fill=ACCENT, width=10)
                draw.polygon([(520,y+gap-42),(560,y+gap-42),(540,y+gap-12)], fill=ACCENT)
    elif t == "before_after":
        _text(draw, (SAFE_X, 280), "BEFORE", 34, WARN, True)
        draw.rounded_rectangle((SAFE_X, 350, WIDTH-SAFE_X, 760), 24, fill=CARD, outline=RULE, width=4)
        _text(draw, (540, 555), scene.before, 49, MUTED, False, 800, 18, "mm")
        _text(draw, (SAFE_X, 875), "AFTER", 34, ACCENT, True)
        draw.rounded_rectangle((SAFE_X, 945, WIDTH-SAFE_X, 1500), 35, fill=CARD, outline=ACCENT, width=4)
        _text(draw, (540, 1220), scene.after, 50, INK, True, 800, 18, "mm")
    elif t == "quiz":
        _text(draw, (540, 390), "QUICK CHECK", 38, ACCENT, True, 850, anchor="mm")
        _text(draw, (540, 620), scene.question, 66, INK, True, 850, 20, "mm")
        for i, answer in enumerate(scene.answers):
            y = 870+i*230
            draw.rounded_rectangle((110, y, 970, y+155), 35, fill=CARD, outline=ACCENT if i == scene.correct_index else MUTED, width=4)
            _text(draw, (170, y+77), f"{chr(65+i)}   {answer}", 43, INK, True, 730, 12, "lm")
    elif t == "cta":
        _text(draw, (540, 690), scene.title, 76, ACCENT, True, 900, 25, "mm")
        _text(draw, (540, 1050), scene.subtitle, 48, INK, False, 820, 18, "mm")
        _text(draw, (540, 1510), "SAVE • PRACTISE • IMPROVE", 30, MUTED, True, 850, anchor="mm")
    _subtitle(draw, scene.narration)
    return image


def render_video(storyboard: Storyboard, output: Path, work_dir: Path, audio_dir: Path,
                 voice_id: str, tts_model: str, speech_speed: float = 1.0) -> dict:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required but was not found")
    work_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)
    clips = []
    audio_clips = []
    tts_usage = []
    timestamps = []
    cursor = 0.0
    for index, scene in enumerate(storyboard.scenes):
        still = work_dir / f"{index+1:02d}.png"
        clip = work_dir / f"{index+1:02d}.mp4"
        audio = audio_dir / f"{index+1:02d}.mp3"
        draw_scene(scene, index, len(storyboard.scenes)).save(still)
        usage = elevenlabs_speech(scene.narration, audio, voice_id, tts_model, speech_speed)
        tts_usage.append(usage)
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(audio)], capture_output=True, text=True, check=True)
        scene.duration = max(scene.duration, float(probe.stdout.strip()) + 1.0)
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(still), "-i", str(audio),
            "-t", str(scene.duration), "-r", str(FPS), "-vf", f"scale={WIDTH}:{HEIGHT},format=yuv420p", "-af", "apad",
            "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac", "-shortest", str(clip)
        ], check=True)
        clips.append(clip)
        audio_clips.append(audio)
        words = scene.narration.split()
        step = scene.duration / max(len(words), 1)
        timestamps.extend({"word":word, "start":round(cursor+i*step,3), "end":round(cursor+(i+1)*step,3), "scene_id":scene.id} for i,word in enumerate(words))
        cursor += scene.duration
    concat = work_dir / "concat.txt"
    concat.write_text("".join(f"file '{p.resolve()}'\n" for p in clips), encoding="utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(output)], check=True)
    audio_concat = audio_dir / "concat.txt"
    audio_concat.write_text("".join(f"file '{p.resolve()}'\n" for p in audio_clips), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(audio_concat), "-c:a", "pcm_s16le", str(audio_dir / "narration.wav")], check=True)
    (audio_dir / "timestamps.json").write_text(json.dumps(timestamps, indent=2), encoding="utf-8")
    aggregate = {
        "provider":"elevenlabs", "model":tts_model, "speed":speech_speed,
        "characters":sum(x["characters"] for x in tts_usage),
        "provider_character_cost":sum(x["provider_character_cost"] for x in tts_usage),
        "estimated_cost_usd":round(sum(x["estimated_cost_usd"] for x in tts_usage), 6),
        "elapsed_seconds":round(sum(x["elapsed_seconds"] for x in tts_usage), 3),
        "requests":len(tts_usage), "request_details":tts_usage,
        "video_duration_seconds":round(sum(s.duration for s in storyboard.scenes), 3),
    }
    (audio_dir / "usage.json").write_text(json.dumps(aggregate, indent=2), encoding="utf-8")
    return aggregate
