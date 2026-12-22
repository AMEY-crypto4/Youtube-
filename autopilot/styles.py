"""Video formats. Each item is told in one of several clearly different ways so the channel
is not one repeated template: layout, opening, motion and pacing all change.

  standard  hook, points, outro (the original layout)
  tf        "True or false?" quiz with a 3-2-1 countdown, then a mint TRUE reveal
  number    giant hero number opens the video
  list      "N snacks": numbered points with big numerals, faster pace
  quote     quote card on a flat dark background, slower, calmer pace

The plan per topic lives in brand.yaml (`style_plan`); an item can override it with `style:`.
"""
from __future__ import annotations

import re
from functools import lru_cache
from dataclasses import dataclass

from . import config, content
from .content import Item

STYLES = ("standard", "tf", "number", "list", "quote")
NUMBER_RE = re.compile(r"\d[\d,.]*\s?(?:million|billion|thousand|%|percent)?", re.I)


@dataclass
class Seg:
    kind: str                 # frame layout, see render_image.render_style_frame
    text: str = ""            # text shown
    speak: str | None = None  # text spoken (None = silent for `hold` seconds)
    hold: float = 0.0
    speed: float = 1.0
    motion: str = "in"        # in | out | none
    extra: str = ""           # e.g. the hero number


def hero_number(item: Item) -> str | None:
    m = NUMBER_RE.search(item.hook)
    if not m:
        return None
    value = m.group(0).strip().rstrip(".,")
    return value if re.search(r"\d", value) and len(value) <= 12 else None


@lru_cache(maxsize=32)
def _peers(library, topic: str) -> list[str]:
    return sorted(i.id for i in content.load_all() if i.topic == topic)


def pick_style(item: Item) -> str:
    explicit = item.data.get("style")
    if explicit:
        return explicit
    plan = config.brand().get("style_plan", {}).get(item.topic) or ["standard"]
    peers = _peers(config.LIBRARY, item.topic)
    idx = peers.index(item.id) if item.id in peers else 0
    style = plan[idx % len(plan)]
    if style == "number" and not hero_number(item):
        style = "tf" if item.topic == "facts" else "standard"
    return style


def segments(item: Item, style: str, cta: str) -> list[Seg]:
    pts, hook = item.points, item.hook
    out: list[Seg] = []
    if style == "tf":
        out += [Seg("tf_q", hook, speak=f"True or false? {hook}", speed=1.05)]
        out += [Seg("count", n, speak=None, hold=0.9, motion="out") for n in ("3", "2", "1")]
        out += [Seg("reveal", "TRUE", speak="That's true!", motion="out")]
        out += [Seg("point", p) for p in pts]
    elif style == "number":
        out += [Seg("number", hook, speak=hook, extra=hero_number(item) or "", motion="out")]
        out += [Seg("point", p, speak=p) for p in pts]
    elif style == "list":
        out += [Seg("list_hook", hook, speak=f"{len(pts)} quick snacks. {hook}", speed=1.08)]
        out += [Seg("list_point", p, speak=p, speed=1.08, extra=f"{n}") for n, p in enumerate(pts, 1)]
    elif style == "quote":
        out += [Seg("quote_hook", hook, speak=hook, speed=0.92, motion="out")]
        out += [Seg("quote_point", p, speak=p, speed=0.92) for p in pts]
    else:
        out += [Seg("hook", hook)] + [Seg("point", p) for p in pts]
    out.append(Seg("outro", cta, speed=1.0 if style != "quote" else 0.92))
    for s in out:
        if s.speak is None and s.hold == 0.0 and s.kind not in ("count",):
            s.speak = s.text
    return out
