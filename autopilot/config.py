"""Loads the brand kit and schedule. Nothing else in the project hard-codes styling."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
BRAND_FILE = ROOT / "brand" / "brand.yaml"
SCHEDULE_FILE = ROOT / "config" / "schedule.yaml"
LIBRARY = ROOT / "content" / "library"
SCHEMA_FILE = ROOT / "content" / "schema.json"
PUBLISH_LOG = ROOT / "data" / "published.jsonl"
OUT_DIR = ROOT / "out"
CACHE_DIR = ROOT / ".cache"

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def hex_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


@lru_cache(maxsize=1)
def brand() -> dict:
    data = yaml.safe_load(BRAND_FILE.read_text(encoding="utf-8"))
    voice = os.environ.get("TTS_VOICE")
    if voice:
        data["video"]["voice"] = voice
    return data


@lru_cache(maxsize=1)
def schedule() -> dict:
    return yaml.safe_load(SCHEDULE_FILE.read_text(encoding="utf-8"))


def font_path(weight: str) -> str:
    return str(ROOT / brand()["fonts"][weight])


def topic_cfg(topic: str) -> dict:
    return brand()["topics"][topic]


def check_brand() -> list[str]:
    """Return a list of problems with the brand kit (empty = fine)."""
    problems: list[str] = []
    b = brand()
    for key in ("brand", "colors", "fonts", "topics", "cta_lines", "video", "post"):
        if key not in b:
            problems.append(f"brand.yaml: missing section '{key}'")
    if problems:
        return problems
    for weight, rel in b["fonts"].items():
        if not (ROOT / rel).exists():
            problems.append(f"brand.yaml: font file missing for '{weight}': {rel}")
    for name, cfg in b["topics"].items():
        for key in ("label", "accent", "gradient", "requires_sources", "hashtags"):
            if key not in cfg:
                problems.append(f"brand.yaml: topic '{name}' missing '{key}'")
    sched = schedule()
    for day in WEEKDAYS:
        topic = sched["weekly"].get(day)
        if topic not in b["topics"]:
            problems.append(f"schedule.yaml: {day} -> unknown topic '{topic}'")
    return problems
