"""Bulk-render the content library into a browsable folder plus manifest.json.

Layout:  <dest>/<topic>/<id>/{short.mp4, post.png, captions.json, captions.txt}
         <dest>/manifest.json   (one record per item, for the content manager / bulk upload)

Rendering never changes item status: nothing here approves or publishes anything.
"""
from __future__ import annotations

import json
import shutil
from datetime import date
from pathlib import Path

from . import captions, config, outbox
from .content import Item

FILES = ("short.mp4", "post.png", "captions.json", "captions.txt")


def record(item: Item, folder: Path) -> dict:
    text = captions.build(item)
    rel = folder.name
    return {
        "id": item.id, "topic": item.topic, "subtopic": item.subtopic, "status": item.status,
        "hook": item.hook, "points": item.points, "sources": item.sources, "question": item.question,
        "youtube_title": text["youtube_title"], "youtube_description": text["youtube_description"],
        "caption": text["instagram"], "hashtags": [*config.topic_cfg(item.topic)["hashtags"], *item.tags],
        "video": f"{item.topic}/{rel}/short.mp4", "image": f"{item.topic}/{rel}/post.png",
    }


def export_item(item: Item, dest: Path, backend: str = "edge") -> Path:
    folder = dest / item.topic / item.id
    if all((folder / f).exists() for f in FILES):
        return folder
    out = outbox.build(item, date.today(), backend=backend, formats=["short", "post"])
    folder.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        shutil.copy2(out / f, folder / f)
    shutil.rmtree(out, ignore_errors=True)
    (folder / "meta.json").write_text(json.dumps(record(item, folder), indent=2, ensure_ascii=False), encoding="utf-8")
    return folder


def write_manifest(items: list[Item], dest: Path) -> int:
    rows = []
    for item in items:
        folder = dest / item.topic / item.id
        meta = folder / "meta.json"
        if meta.exists():
            rows.append(json.loads(meta.read_text(encoding="utf-8")))
    (dest / "manifest.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    return len(rows)
