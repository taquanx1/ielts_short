from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Iterable, Iterator
from urllib.parse import urlparse

import httpx

from .models import Engagement, SourceComment, SourceNote


def iter_jsonl(path: Path) -> Iterator[dict]:
    with path.open(encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON on {path}:{line_no}: {exc}") from exc


def input_files(path: Path) -> Iterable[Path]:
    if path.is_file():
        yield path
    elif path.is_dir():
        yield from sorted(path.glob("*.jsonl"))
    else:
        raise FileNotFoundError(path)


def _flatten_comments(items: list) -> list[SourceComment]:
    found = []
    def visit(comment: dict) -> None:
        content = str(comment.get("content", "")).strip()
        if content:
            found.append(SourceComment(content=content, like_count=int(comment.get("like_count") or 0)))
        for reply in comment.get("replies") or []:
            visit(reply)
    for item in items:
        visit(item)
    return sorted(found, key=lambda c: c.like_count, reverse=True)[:40]


def normalize(raw: dict, origin: Path) -> SourceNote:
    interaction = (raw.get("metadata") or {}).get("interaction") or {}
    photos = raw.get("photos") or []
    note_id = str(raw.get("note_id") or raw.get("slug") or raw.get("id") or hashlib.sha256(json.dumps(raw, sort_keys=True).encode()).hexdigest()[:24])
    curated = {}
    if raw.get("tip") and raw.get("weak_example") and raw.get("band7_example"):
        curated = {
            key: raw[key] for key in (
                "slug", "module", "task", "criterion", "priority", "lesson_question", "tip",
                "band6_problem", "band7_target", "micro_method", "weak_example", "band7_example",
                "quick_check", "why_it_moves_6_to_7", "sources",
            ) if key in raw
        }
    return SourceNote(
        source_id=note_id,
        source_url=str(raw.get("note_url") or ""),
        title=str(raw.get("title") or raw.get("lesson_question") or raw.get("slug") or ""),
        description=str(raw.get("desc") or raw.get("description") or raw.get("tip") or ""),
        tags=[str(x) for x in raw.get("tags") or [raw.get("task"), raw.get("criterion")] if x],
        image_urls=[str(p.get("url")) for p in photos if isinstance(p, dict) and p.get("url")],
        comments=_flatten_comments(raw.get("comments") or []),
        engagement=Engagement(
            likes=int(interaction.get("liked_count") or 0),
            saves=int(interaction.get("collected_count") or 0),
            shares=int(interaction.get("share_count") or 0),
            comments=int(interaction.get("comment_count") or 0),
        ),
        provenance={"input_file": str(origin), "platform": str(raw.get("platform") or "xhs")},
        curated_content=curated,
    )


def cache_images(note: SourceNote, cache_root: Path) -> SourceNote:
    target = cache_root / note.source_id
    target.mkdir(parents=True, exist_ok=True)
    paths = []
    headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.xiaohongshu.com/"}
    with httpx.Client(follow_redirects=True, timeout=20, headers=headers) as client:
        for i, url in enumerate(note.image_urls):
            suffix = Path(urlparse(url).path).suffix or ".webp"
            path = target / f"photo_{i:02d}{suffix}"
            if not path.exists():
                try:
                    response = client.get(url.replace("http://", "https://"))
                    response.raise_for_status()
                    path.write_bytes(response.content)
                except Exception:
                    continue
            paths.append(str(path.resolve()))
    return note.model_copy(update={"image_paths": paths})
