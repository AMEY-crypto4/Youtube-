"""Platform-ready text for every post, so any asset can be shared with one copy-paste."""
from __future__ import annotations

from . import config
from .content import Item


def _hashtags(item: Item, limit: int) -> list[str]:
    b = config.brand()
    tags = [*config.topic_cfg(item.topic)["hashtags"], *item.tags, *b["base_hashtags"]]
    seen, out = set(), []
    for t in tags:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out[:limit]


def _sources(item: Item) -> str:
    return ("Sources: " + "; ".join(item.sources)) if item.sources else ""


def build(item: Item) -> dict[str, str]:
    b = config.brand()
    footer = b["caption_footer"].format(handle=b["brand"]["handle"])
    disclaimer = config.topic_cfg(item.topic).get("disclaimer", "")
    body = "\n".join(f"• {p}" for p in item.points)
    tags = " ".join("#" + t for t in _hashtags(item, 8))

    title = item.hook if len(item.hook) <= 88 else item.hook[:85].rstrip() + "..."
    youtube_title = f"{title} #Shorts"
    youtube_desc = "\n\n".join(x for x in (item.hook, body, _sources(item), disclaimer, footer, tags) if x)

    long_form = "\n\n".join(x for x in (item.hook, body, _sources(item), disclaimer, footer, tags) if x)

    threads = "\n\n".join(x for x in (item.hook, "\n".join(item.points[:2]), f"Follow {b['brand']['handle']} for more.") if x)
    if len(threads) > 480:
        threads = f"{item.hook}\n\nFollow {b['brand']['handle']} for more."
    whatsapp = "\n\n".join(x for x in (f"*{item.hook}*", body, _sources(item), disclaimer, f"{b['brand']['handle']}") if x)

    return {
        "youtube_title": youtube_title[:100],
        "youtube_description": youtube_desc,
        "instagram": long_form,
        "facebook": long_form,
        "threads": threads,
        "whatsapp": whatsapp,
    }


def text_posts(item: Item) -> dict[str, str]:
    """Written (text-only) posts, one per platform, each within that platform's limits.

    Closes with the item's discussion question to invite comments.
    """
    b = config.brand()
    handle = b["brand"]["handle"]
    disclaimer = config.topic_cfg(item.topic).get("disclaimer", "")
    numbered = "\n".join(f"{n}. {p}" for n, p in enumerate(item.points, start=1))
    question = f"Question: {item.question}" if item.question else ""
    tags = " ".join("#" + t for t in _hashtags(item, 5))
    full = "\n\n".join(x for x in (item.hook, numbered, _sources(item), disclaimer, question, f"Follow {handle} for a new lesson every day.", tags) if x)

    # Threads: 500 characters max. Drop detail until it fits, never cut mid-sentence.
    threads = ""
    for n_points in range(len(item.points), 0, -1):
        body = "\n".join(f"{n}. {p}" for n, p in enumerate(item.points[:n_points], start=1))
        candidate = "\n\n".join(x for x in (item.hook, body, disclaimer, question) if x)
        if len(candidate) <= 480:
            threads = candidate
            break
    if not threads:
        threads = "\n\n".join(x for x in (item.hook, disclaimer, question) if x)[:480]

    wa_body = "\n".join(f"{n}. {p}" for n, p in enumerate(item.points, start=1))
    whatsapp = "\n\n".join(x for x in (f"*{item.hook}*", wa_body, disclaimer, question, handle) if x)
    return {
        "threads": threads,
        "facebook": full,
        "instagram_caption": full,
        "whatsapp_channel": whatsapp,
        "youtube_community": full,
    }
