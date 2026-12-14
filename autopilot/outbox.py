"""Writes every asset for one item into out/<date>-<id>/ - the folder uploaded as a workflow
artifact, so any post can also be shared manually (e.g. to a WhatsApp Channel) from a phone."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from . import captions, config, render_image, render_video
from .content import Item


def build(item: Item, day: date, backend: str = "edge", formats: list[str] | None = None) -> Path:
    out = config.OUT_DIR / f"{day.isoformat()}-{item.id}"
    out.mkdir(parents=True, exist_ok=True)
    formats = formats or item.formats
    text = captions.build(item)
    (out / "captions.json").write_text(json.dumps(text, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "captions.txt").write_text(
        "\n\n".join(f"===== {k.upper()} =====\n{v}" for k, v in text.items()), encoding="utf-8"
    )
    if "text" in formats:
        posts = captions.text_posts(item)
        (out / "text-posts.json").write_text(json.dumps(posts, indent=2, ensure_ascii=False), encoding="utf-8")
        (out / "text-posts.txt").write_text(
            "\n\n".join(f"===== {k.upper()} =====\n{v}" for k, v in posts.items()), encoding="utf-8"
        )
    if "post" in formats:
        render_image.render_post(item, out / "post.png")
    if "carousel" in formats:
        render_image.render_carousel(item, out / "carousel")
    if "short" in formats:
        render_video.render_short(item, out, backend=backend)
    return out
