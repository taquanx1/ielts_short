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

WIDTH, HEIGHT, FPS = 1080, 1920, 30
MAX_NON_NARRATION_SECONDS = 0.9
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


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+|;\s+", text) if part.strip()]


def _single_line_captions(text: str) -> list[str]:
    measure = ImageDraw.Draw(Image.new("RGB", (WIDTH, 100), "white"))
    font = _font(62, True)
    captions = []
    for sentence in _sentences(text):
        captions.extend(_wrap(measure, sentence, font, 890))
    return [caption for caption in captions if caption]


def _ass_time(seconds: float) -> str:
    centis = round(seconds * 100)
    hours, rem = divmod(centis, 360000)
    minutes, rem = divmod(rem, 6000)
    secs, cs = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def _write_subtitles(path: Path, narration: str, audio_duration: float) -> list[dict]:
    sentences = _single_line_captions(narration)
    weights = [max(len(sentence), 8) for sentence in sentences]
    total_weight = sum(weights)
    cursor = 0.0
    events = []
    for sentence, weight in zip(sentences, weights):
        duration = audio_duration * weight / total_weight
        end = min(audio_duration, cursor + duration)
        safe = sentence.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}").replace("\n", " ")
        events.append({"text": sentence, "start": round(cursor, 3), "end": round(end, 3)})
        cursor = end
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,Arial,52,&H00FFFFFF,&H00FFFFFF,&H20000000,&H800F0F0F,-1,0,0,0,100,100,0,0,3,0,0,2,70,70,85,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    for event in events:
        safe = event["text"].replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}").replace("\n", " ")
        lines.append(f"Dialogue: 0,{_ass_time(event['start'])},{_ass_time(event['end'])},Caption,,0,0,0,,{safe}")
    path.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return events


def _caption_overlay(text: str) -> Image.Image:
    """Return a transparent full-frame subtitle layer."""
    image = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    size = 62
    measure = ImageDraw.Draw(image)
    while size >= 52:
        font = _font(size, True)
        if measure.textbbox((0, 0), text, font=font)[2] <= 890:
            break
        size -= 2
    bbox = measure.textbbox((0, 0), text, font=font)
    text_height = bbox[3] - bbox[1]
    panel_height = round(text_height * 1.5)
    center_y = 1515
    panel = ImageDraw.Draw(image)
    panel.rounded_rectangle(
        (45, center_y - panel_height // 2, 1035, center_y + panel_height // 2),
        min(28, panel_height // 3), fill=(72, 78, 86, 128),
    )
    draw = ImageDraw.Draw(image)
    draw.text((540, 1515), text, font=font, fill="#ffffff", anchor="mm")
    return image


def _caption_frame(base: Image.Image, text: str) -> Image.Image:
    return Image.alpha_composite(base.convert("RGBA"), _caption_overlay(text)).convert("RGB")


def _scene_content_region(scene) -> tuple[int, int, int, int]:
    """Return one complete visual group that enters once and then remains visible."""
    if scene.type == "title_card":
        return (55, 350, 970, 900)
    if scene.type == "sentence_highlight":
        return (55, 350, 970, 1080)
    if scene.type == "reasoning_chain":
        return (55, 230, 970, 1210)
    if scene.type == "before_after":
        return (55, 220, 970, 1300)
    if scene.type == "quiz":
        return (55, 280, 970, 1120)
    return (55, 85, 970, 1275)


def _slide_filter(scene, scene_index: int) -> str:
    """Slide the complete scene content in once; keep header and captions stationary."""
    x, y, width, height = _scene_content_region(scene)
    start, end = 0.14, 0.52
    if scene_index % 2:
        position = f"if(lt(t,{start}),-{width},if(lt(t,{end}),-{width}+({x}+{width})*(t-{start})/({end}-{start}),{x}))"
    else:
        position = f"if(lt(t,{start}),W,if(lt(t,{end}),W-(W-{x})*(t-{start})/({end}-{start}),{x}))"
    return (
        f"[0:v]scale={WIDTH}:{HEIGHT}[page];"
        f"[1:v]scale={width}:{height}[element];"
        f"[2:v]scale={WIDTH}:{HEIGHT},format=rgba[caption];"
        f"[page][element]overlay=x='{position}':y={y}:eval=frame[entered];"
        f"[entered][caption]overlay=0:0,format=yuv420p[out]"
    )


def _write_transition_sfx(path: Path, duration: float) -> None:
    """Create one quiet deterministic whoosh for the scene entrance."""
    rate = 44100
    samples = [0.0] * max(1, int(duration * rate))
    effect_length = int(0.22 * rate)
    start = int(0.14 * rate)
    for i in range(effect_length):
        target = start + i
        if target >= len(samples):
            break
        progress = i / effect_length
        envelope = math.sin(math.pi * progress) * (1 - progress)
        frequency = 900 - 520 * progress
        samples[target] += 0.10 * envelope * math.sin(2 * math.pi * frequency * i / rate)
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        pcm = bytearray()
        for sample in samples:
            value = max(-32767, min(32767, int(sample * 32767)))
            pcm.extend(value.to_bytes(2, "little", signed=True))
        audio.writeframes(bytes(pcm))


def draw_scene(scene, index: int, total: int) -> Image.Image:
    t = scene.type
    if t == "cta":
        image = Image.new("RGB", (WIDTH, HEIGHT), "#e5e7eb")
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((55, 85, 1025, 1360), 28, fill="#ffffff", outline="#d1d5db", width=3)
        draw.rounded_rectangle((55, 85, 1025, 185), 28, fill="#f3f4f6")
        draw.rectangle((55, 145, 1025, 185), fill="#f3f4f6")
        for x in (100, 140, 180):
            draw.ellipse((x-12, 123-12, x+12, 123+12), fill="#d1d5db")
        draw.rounded_rectangle((760, 111, 970, 157), 23, fill="#dcfce7")
        _text(draw, (865, 134), "REAL OUTPUT", 24, "#16a34a", True, 180, anchor="mm")
        _text(draw, (105, 245), "IELTS WRITING FEEDBACK", 29, "#6b7280", True, 650)
        _text(draw, (105, 315), "See exactly how to improve", 43, "#333333", True, 620)
        _text(draw, (105, 385), "your next IELTS paragraph", 43, "#333333", True, 620)
        draw.ellipse((785, 245, 955, 415), fill="#22c55e")
        draw.ellipse((805, 265, 935, 395), fill="#ffffff")
        _text(draw, (870, 315), "FREE", 37, "#333333", True, 110, anchor="mm")
        _text(draw, (870, 355), "PRACTICE", 19, "#6b7280", True, 110, anchor="mm")
        labels = [("Task Response", .78), ("Coherence", .70), ("Vocabulary", .82), ("Grammar", .74)]
        for i, (label, progress) in enumerate(labels):
            x = 105 + (i % 2) * 455
            y = 515 + (i // 2) * 170
            _text(draw, (x, y), label, 27, "#333333", True, 350)
            draw.rounded_rectangle((x, y+48, x+360, y+62), 7, fill="#e5e7eb")
            draw.rounded_rectangle((x, y+48, x+360*progress, y+62), 7, fill="#22c55e")
            _text(draw, (x, y+82), "Clear, actionable feedback", 23, "#6b7280", False, 360)
        draw.rounded_rectangle((85, 890, 995, 1015), 18, fill="#fffbeb", outline="#fef3c7", width=3)
        _text(draw, (540, 952), "INSTANT CORRECTIONS  •  EXAMINER-STYLE NOTES", 26, "#92400e", True, 820, anchor="mm")
        _text(draw, (540, 1100), "Follow for daily IELTS tips", 43, "#333333", True, 850, anchor="mm")
        draw.rounded_rectangle((170, 1170, 910, 1285), 28, fill="#22c55e")
        _text(draw, (540, 1227), "Practice free at DearKiwi.com", 40, "#ffffff", True, 680, anchor="mm")
        return image
    image, draw = _base(index + 1, total)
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
    return image


def narrated_scene_duration(audio_duration: float, scene_index: int) -> float:
    """Keep every post-narration visual tail safely below one encoded second."""
    tail = 0.2 if scene_index == 0 else MAX_NON_NARRATION_SECONDS
    return audio_duration + tail


def render_video(storyboard: Storyboard, output: Path, work_dir: Path, audio_dir: Path,
                 voice_id: str, tts_model: str, speech_speed: float = 1.0,
                 tts_config: Optional[ElevenLabsConfig] = None) -> dict:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is required but was not found")
    work_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)
    clips = []
    audio_clips = []
    tts_usage = []
    timestamps = []
    subtitles = {}
    cursor = 0.0
    for index, scene in enumerate(storyboard.scenes):
        still = work_dir / f"{index+1:02d}.png"
        clip = work_dir / f"{index+1:02d}.mp4"
        audio = audio_dir / f"{index+1:02d}.mp3"
        subtitle = work_dir / f"{index+1:02d}.ass"
        draw_scene(scene, index, len(storyboard.scenes)).save(still)
        usage = elevenlabs_speech(scene.narration, audio, voice_id, tts_model, speech_speed, tts_config)
        tts_usage.append(usage)
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(audio)], capture_output=True, text=True, check=True)
        audio_duration = float(probe.stdout.strip())
        # Scene timing is governed by measured speech. Never retain nominal padding
        # that could create a non-narrated tail longer than one second.
        scene.duration = narrated_scene_duration(audio_duration, index)
        subtitle_events = _write_subtitles(subtitle, scene.narration, audio_duration)
        sfx = work_dir / f"{index+1:02d}_transitions.wav"
        _write_transition_sfx(sfx, scene.duration)
        base_image = Image.open(still).convert("RGB")
        segment_clips = []
        for event_index, event in enumerate(subtitle_events):
            caption_still = work_dir / f"{index+1:02d}_caption_{event_index+1:02d}.png"
            blank_still = work_dir / f"{index+1:02d}_blank_{event_index+1:02d}.png"
            element_still = work_dir / f"{index+1:02d}_element_{event_index+1:02d}.png"
            caption_overlay = work_dir / f"{index+1:02d}_caption_overlay_{event_index+1:02d}.png"
            caption_clip = work_dir / f"{index+1:02d}_caption_{event_index+1:02d}.mp4"
            caption_image = _caption_frame(base_image, event["text"])
            caption_image.save(caption_still)
            if event_index == 0:
                x, y, region_width, region_height = _scene_content_region(scene)
                # Extract from the clean page so the moving layer contains the whole
                # textbook group but never contains a fragment of the fixed subtitle.
                element = base_image.crop((x, y, x + region_width, y + region_height))
                blank_base = base_image.copy()
                blank_draw = ImageDraw.Draw(blank_base)
                blank_draw.rectangle(
                    (x, y, x + region_width, y + region_height),
                    fill="#e5e7eb" if scene.type == "cta" else BG,
                )
                blank_base.save(blank_still)
                element.save(element_still)
                _caption_overlay(event["text"]).save(caption_overlay)
                subprocess.run([
                    "ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(blank_still),
                    "-loop", "1", "-i", str(element_still),
                    "-loop", "1", "-i", str(caption_overlay),
                    "-t", str(event["end"] - event["start"]), "-r", str(FPS),
                    "-filter_complex", _slide_filter(scene, index), "-map", "[out]",
                    "-c:v", "libx264", "-preset", "veryfast", str(caption_clip)
                ], check=True)
            else:
                subprocess.run([
                    "ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(caption_still),
                    "-t", str(event["end"] - event["start"]), "-r", str(FPS),
                    "-vf", f"scale={WIDTH}:{HEIGHT},format=yuv420p",
                    "-c:v", "libx264", "-preset", "veryfast", str(caption_clip)
                ], check=True)
            segment_clips.append(caption_clip)
        pause_duration = max(0.05, scene.duration - audio_duration)
        pause_clip = work_dir / f"{index+1:02d}_caption_pause.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(still),
            "-t", str(pause_duration), "-r", str(FPS), "-vf", f"scale={WIDTH}:{HEIGHT},format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", str(pause_clip)
        ], check=True)
        segment_clips.append(pause_clip)
        segment_list = work_dir / f"{index+1:02d}_caption_concat.txt"
        segment_list.write_text("".join(f"file '{p.resolve()}'\n" for p in segment_clips), encoding="utf-8")
        silent_scene = work_dir / f"{index+1:02d}_silent.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(segment_list), "-c", "copy", str(silent_scene)], check=True)
        subprocess.run([
            "ffmpeg", "-y", "-loglevel", "error", "-i", str(silent_scene), "-i", str(audio), "-i", str(sfx),
            "-t", str(scene.duration), "-filter_complex", "[1:a][2:a]amix=inputs=2:duration=longest,apad[mixed]",
            "-map", "0:v", "-map", "[mixed]", "-c:v", "copy", "-c:a", "aac", "-shortest", str(clip)
        ], check=True)
        clips.append(clip)
        audio_clips.append(audio)
        subtitles[scene.id] = subtitle_events
        words = scene.narration.split()
        step = audio_duration / max(len(words), 1)
        timestamps.extend({"word":word, "start":round(cursor+i*step,3), "end":round(cursor+(i+1)*step,3), "scene_id":scene.id} for i,word in enumerate(words))
        cursor += scene.duration
    concat = work_dir / "concat.txt"
    concat.write_text("".join(f"file '{p.resolve()}'\n" for p in clips), encoding="utf-8")
    output.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(output)], check=True)
    audio_concat = audio_dir / "concat.txt"
    audio_concat.write_text("".join(f"file '{p.resolve()}'\n" for p in audio_clips), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(audio_concat), "-c:a", "pcm_s16le", str(audio_dir / "narration.wav")], check=True)
    aggregate = {
        "provider":"elevenlabs", "model":tts_model, "speed":speech_speed,
        "characters":sum(x["characters"] for x in tts_usage),
        "provider_character_cost":sum(x["provider_character_cost"] for x in tts_usage),
        "estimated_cost_usd":round(sum(x["estimated_cost_usd"] for x in tts_usage), 6),
        "elapsed_seconds":round(sum(x["elapsed_seconds"] for x in tts_usage), 3),
        "requests":len(tts_usage), "request_details":tts_usage,
        "video_duration_seconds":round(sum(s.duration for s in storyboard.scenes), 3),
        "maximum_non_narration_seconds": MAX_NON_NARRATION_SECONDS,
        "word_timestamps": timestamps,
        "subtitle_events": subtitles,
    }
    return aggregate
