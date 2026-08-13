#!/usr/bin/env python3
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="Summarise per-video generation time and API cost")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = []
    for path in sorted(args.output.glob("*/manifest.json")):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        usage = manifest.get("usage", {})
        rows.append({
            "source_id": manifest.get("source_note_id"),
            "topic": manifest.get("topic"),
            "duration_seconds": manifest.get("duration"),
            "wall_time_seconds": usage.get("wall_time_seconds"),
            "llm_cost_usd": usage.get("llm", {}).get("cost_usd"),
            "tts_characters": usage.get("tts", {}).get("billable_characters"),
            "tts_cost_usd": usage.get("tts", {}).get("estimated_cost_usd"),
        })
    print(json.dumps({"videos": rows, "count": len(rows)}, indent=2))


if __name__ == "__main__":
    main()
