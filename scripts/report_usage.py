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
            "tts_characters": usage.get("tts", {}).get("characters"),
            "tts_provider_character_cost": usage.get("tts", {}).get("provider_character_cost"),
            "tts_cost_usd": usage.get("tts", {}).get("estimated_cost_usd"),
        })
    totals = {
        "wall_time_seconds": round(sum(x["wall_time_seconds"] or 0 for x in rows), 3),
        "llm_cost_usd": round(sum(x["llm_cost_usd"] or 0 for x in rows), 6),
        "tts_characters": sum(x["tts_characters"] or 0 for x in rows),
        "tts_cost_usd": round(sum(x["tts_cost_usd"] or 0 for x in rows), 6),
    }
    totals["api_cost_usd"] = round(totals["llm_cost_usd"] + totals["tts_cost_usd"], 6)
    print(json.dumps({"videos": rows, "count": len(rows), "totals": totals}, indent=2))


if __name__ == "__main__":
    main()
