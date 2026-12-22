"""Decides what to publish today and how much content is left in the buffer."""
from __future__ import annotations

import json
from collections import Counter
from datetime import date

from . import config
from .content import Item


def topic_for(day: date) -> str:
    return config.schedule()["weekly"][config.WEEKDAYS[day.weekday()]]


def already_published_on(day: date) -> bool:
    if not config.PUBLISH_LOG.exists():
        return False
    for line in config.PUBLISH_LOG.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue  # a torn line must not stop the pipeline; `doctor` reports it
        if isinstance(entry, dict) and entry.get("date") == day.isoformat() and entry.get("ok"):
            return True
    return False


def pick_next(items: list[Item], day: date) -> Item | None:
    """Oldest approved item for today's scheduled topic; falls back to any approved item
    so a gap in one topic never means a missed day."""
    approved = sorted((i for i in items if i.status == "approved"), key=lambda i: i.id)
    # An item the owner pinned to this day in the content manager wins (if it is approved).
    from . import manager

    pinned = manager.pins().get(day.isoformat(), {}).get("video")
    for item in approved:
        if item.id == pinned:
            return item
    wanted = topic_for(day)
    for item in approved:
        if item.topic == wanted:
            return item
    return approved[0] if approved else None


def runway(items: list[Item]) -> dict:
    """How many days of content are ready, per topic and overall.

    Per topic: approved items / (times that topic appears per week / 7).
    Overall: the smallest per-topic figure, i.e. when the first gap appears.
    """
    per_week = Counter(config.schedule()["weekly"].values())
    approved = Counter(i.topic for i in items if i.status == "approved")
    drafts = Counter(i.topic for i in items if i.status == "draft")
    published = Counter(i.topic for i in items if i.status == "published")
    topics = {}
    for topic in config.brand()["topics"]:
        weekly = per_week.get(topic, 0)
        days = (approved.get(topic, 0) / weekly * 7) if weekly else float("inf")
        topics[topic] = {
            "approved": approved.get(topic, 0),
            "draft": drafts.get(topic, 0),
            "published": published.get(topic, 0),
            "per_week": weekly,
            "days": round(days, 1) if days != float("inf") else None,
        }
    finite = [t["days"] for t in topics.values() if t["days"] is not None]
    return {"topics": topics, "days": min(finite) if finite else 0.0}


def published_ids() -> set[str]:
    """Item ids that the publish log says went out successfully (a second guard against reposting)."""
    ids: set[str] = set()
    if config.PUBLISH_LOG.exists():
        for line in config.PUBLISH_LOG.read_text(encoding="utf-8").splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict) and entry.get("ok") and entry.get("id") and entry.get("youtube_video_id"):
                ids.add(entry["id"])
    return ids
