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

from . import captions, config, outbox, styles
from .content import Item

FILES = ("short.mp4", "post.png", "captions.json", "captions.txt")


def record(item: Item, folder: Path) -> dict:
    text = captions.build(item)
    rel = folder.name
    return {
        "id": item.id, "topic": item.topic, "subtopic": item.subtopic, "status": item.status,
        "hook": item.hook, "points": item.points, "sources": item.sources, "question": item.question,
        "youtube_title": text["youtube_title"], "youtube_description": text["youtube_description"],
        "caption": text["instagram"], "style": styles.pick_style(item), "hashtags": [*config.topic_cfg(item.topic)["hashtags"], *item.tags],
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


def rollout_order(items: list[Item]) -> list[Item]:
    """Best-bet first, never the same topic or format twice in a row when avoidable."""
    scores = config.brand().get("rollout_scores", {})

    def score(i: Item) -> float:
        base = scores.get(i.subtopic, scores.get("default", 2))
        return base + (1 if styles.hero_number(i) else 0) + (0.5 if len(i.hook) <= 55 else 0)

    pool = sorted(items, key=lambda i: (-score(i), i.id))
    out: list[Item] = []
    while pool:
        recent = out[-5:]

        def adjusted(i: Item) -> float:
            pen = 2.0 * sum(1 for r in recent if r.topic == i.topic)
            if out and styles.pick_style(i) == styles.pick_style(out[-1]):
                pen += 1.0
            return score(i) - pen

        pick = max(pool, key=lambda i: (adjusted(i), -pool.index(i)))
        pool.remove(pick)
        out.append(pick)
    return out


def write_manifest(items: list[Item], dest: Path) -> int:
    rows = []
    for rank, item in enumerate(rollout_order(items), start=1):
        folder = dest / item.topic / item.id
        meta = folder / "meta.json"
        if meta.exists():
            row = json.loads(meta.read_text(encoding="utf-8"))
            row.update(rank=rank, style=styles.pick_style(item))
            rows.append(row)
    (dest / "manifest.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    return len(rows)
