from __future__ import annotations

import math
import json
import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .models import Storyboard

WIDTH, HEIGHT, FPS = 1080, 1920, 30
BG = "#081423"
CARD = "#13263d"
INK = "#f5f7fb"
MUTED = "#a9bdd2"
ACCENT = "#52e0b8"
WARN = "#ffba6a"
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
    draw.rounded_rectangle((SAFE_X, 115, WIDTH-SAFE_X, 128), 7, fill=ACCENT)
    draw.rounded_rectangle((SAFE_X, 115, SAFE_X+(WIDTH-2*SAFE_X)*scene_no/total, 128), 7, fill="#ffffff")
    _text(draw, (SAFE_X, 160), "IELTS WRITING • MICRO LESSON", 30, ACCENT, True)
    return image, draw


def draw_scene(scene, index: int, total: int) -> Image.Image:
    image, draw = _base(index + 1, total)
    t = scene.type
    if t == "title_card":
        _text(draw, (WIDTH/2, 700), scene.title, 92, INK, True, 900, 25, "mm")
        _text(draw, (WIDTH/2, 1030), scene.subtitle, 48, MUTED, False, 850, 18, "mm")
    elif t == "sentence_highlight":
        _text(draw, (SAFE_X, 420), "WEAK SENTENCE", 34, WARN, True)
        draw.rounded_rectangle((SAFE_X, 500, WIDTH-SAFE_X, 1210), 42, fill=CARD)
        _text(draw, (WIDTH/2, 820), scene.text, 66, INK, True, 790, 24, "mm")
        _text(draw, (WIDTH/2, 1320), f'Vague: “{scene.highlight}”', 43, WARN, True, 850, 16, "mm")
    elif t == "reasoning_chain":
        _text(draw, (SAFE_X, 300), "BUILD THE LOGIC", 54, INK, True)
        top, gap = 430, 275
        for i, node in enumerate(scene.nodes):
            y = top + i*gap
            draw.rounded_rectangle((135, y, 945, y+155), 35, fill=CARD, outline=ACCENT, width=4)
            _text(draw, (540, y+77), node, 46, INK, True, 720, 12, "mm")
            if i < len(scene.nodes)-1:
                draw.line((540, y+160, 540, y+gap-22), fill=ACCENT, width=10)
                draw.polygon([(520,y+gap-42),(560,y+gap-42),(540,y+gap-12)], fill=ACCENT)
    elif t == "before_after":
        _text(draw, (SAFE_X, 280), "BEFORE", 34, WARN, True)
        draw.rounded_rectangle((SAFE_X, 350, WIDTH-SAFE_X, 760), 35, fill=CARD)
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
    return image


def _scene_audio(text: str, duration: float, path: Path) -> None:
    raw = path.with_suffix(".aiff")
    if shutil.which("say"):
        subprocess.run(["say", "-v", "Samantha", "-r", "185", "-o", str(raw), text], check=True)
        source = ["-i", str(raw)]
    else:
        source = ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", *source, "-af", "apad",
        "-t", str(duration), "-ar", "44100", "-ac", "2", "-c:a", "aac", str(path)
    ], check=True)


def render_video(storyboard: Storyboard, output: Path, work_dir: Path, audio_dir: Path) -> None:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required but was not found")
    work_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)
    clips = []
    audio_clips = []
    timestamps = []
    cursor = 0.0
    for index, scene in enumerate(storyboard.scenes):
        still = work_dir / f"{index+1:02d}.png"
        clip = work_dir / f"{index+1:02d}.mp4"
        audio = audio_dir / f"{index+1:02d}.m4a"
        draw_scene(scene, index, len(storyboard.scenes)).save(still)
        _scene_audio(scene.narration, scene.duration, audio)
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(still), "-i", str(audio),
            "-t", str(scene.duration), "-r", str(FPS), "-vf", f"scale={WIDTH}:{HEIGHT},format=yuv420p",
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
