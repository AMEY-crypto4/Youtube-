"""Content manager: library overview, playlists, review, a day-by-day calendar, an upload manifest
and topic insights from view counts. The UI (autopilot/manager_ui.py) is a thin layer over this module.

Safety: this module never publishes anything. `approve` only changes a draft to approved when the
owner asks for it (the UI button is the owner's click); nothing here touches YouTube or Meta.
"""
from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from . import captions, config, content, planner
from .content import Item

SETTINGS_FILE = config.ROOT / "config" / "manager.yaml"
PLAYLISTS_FILE = config.ROOT / "config" / "playlists.yaml"
PINS_FILE = config.ROOT / "data" / "pins.yaml"
ANALYTICS_FILE = config.ROOT / "data" / "analytics.csv"
PLATFORMS = ("youtube", "instagram", "facebook")
STAT_COLUMNS = ["date", "platform", "item_id", "views", "likes", "comments", "shares"]


class ManagerError(Exception):
    pass


def _yaml(path: Path, default):
    if not path.exists():
        return default
    return yaml.safe_load(path.read_text(encoding="utf-8")) or default


def _write_yaml(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8")
    tmp.replace(path)


# ------------------------------------------------------------------ settings
def settings() -> dict:
    s = _yaml(SETTINGS_FILE, {})
    s.setdefault("timezone", "Asia/Kolkata")
    s.setdefault("post_time", "21:00")
    s.setdefault("image_offset_minutes", 60)
    s.setdefault("plan_days", 90)
    s.setdefault("platforms", {"video": list(PLATFORMS), "image": ["instagram", "facebook"]})
    s.setdefault("upload_batch_per_day", 5)
    return s


def save_settings(new: dict) -> dict:
    s = settings()
    if "timezone" in new:
        ZoneInfo(str(new["timezone"]))  # raises if invalid
        s["timezone"] = str(new["timezone"])
    if "post_time" in new:
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(new["post_time"])):
            raise ManagerError("post_time must look like 19:00")
        s["post_time"] = str(new["post_time"])
    for key, lo, hi in (("image_offset_minutes", 0, 720), ("plan_days", 7, 365), ("upload_batch_per_day", 1, 50)):
        if key in new:
            v = int(new[key])
            if not lo <= v <= hi:
                raise ManagerError(f"{key} must be between {lo} and {hi}")
            s[key] = v
    _write_yaml(SETTINGS_FILE, s)
    return s


# ----------------------------------------------------------------- playlists
def playlists() -> list[dict]:
    return _yaml(PLAYLISTS_FILE, {}).get("playlists", [])


def playlist_members(pl: dict, items: list[Item]) -> list[str]:
    """Hand-picked ids first, then anything matching the playlist's topic/tag rule."""
    ids = list(pl.get("items") or [])
    for i in items:
        if i.id in ids:
            continue
        topic, tag = pl.get("topic"), pl.get("tag")
        if (topic or tag) and (not topic or i.topic == topic) and (not tag or tag in i.tags):
            ids.append(i.id)
    known = {i.id for i in items}
    return [x for x in ids if x in known]


def save_playlist(pl: dict) -> None:
    pid = str(pl.get("id", "")).strip()
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", pid):
        raise ManagerError("playlist id must be lowercase letters, numbers and dashes")
    if not str(pl.get("title", "")).strip():
        raise ManagerError("playlist needs a title")
    clean = {"id": pid, "title": str(pl["title"]).strip(), "description": str(pl.get("description", "")).strip()}
    for k in ("topic", "tag"):
        if pl.get(k):
            clean[k] = str(pl[k])
    clean["items"] = [str(x) for x in pl.get("items", [])]
    data = _yaml(PLAYLISTS_FILE, {})
    lst = [p for p in data.get("playlists", []) if p["id"] != pid]
    lst.append(clean)
    data["playlists"] = sorted(lst, key=lambda p: p["id"])
    _write_yaml(PLAYLISTS_FILE, data)


def delete_playlist(pid: str) -> None:
    data = _yaml(PLAYLISTS_FILE, {})
    data["playlists"] = [p for p in data.get("playlists", []) if p["id"] != pid]
    _write_yaml(PLAYLISTS_FILE, data)


# --------------------------------------------------------------------- pins
def pins() -> dict:
    return _yaml(PINS_FILE, {})


def set_pin(day: str, kind: str, item_id: str | None, items: list[Item]) -> None:
    date.fromisoformat(day)
    if kind not in ("video", "image"):
        raise ManagerError("kind must be video or image")
    data = pins()
    if item_id:
        item = next((i for i in items if i.id == item_id), None)
        if not item:
            raise ManagerError(f"unknown item {item_id}")
        if item.status == "published":
            raise ManagerError(f"{item_id} is already published")
        need = "short" if kind == "video" else "post"
        if need not in item.formats:
            raise ManagerError(f"{item_id} does not have the '{need}' format")
        data.setdefault(day, {})[kind] = item_id
    else:
        data.get(day, {}).pop(kind, None)
        if not data.get(day):
            data.pop(day, None)
    _write_yaml(PINS_FILE, dict(sorted(data.items())))


# ------------------------------------------------------------------ calendar
def _queue(items: list[Item], fmt: str, include_drafts: bool) -> dict[str, list[Item]]:
    by_topic: dict[str, list[Item]] = defaultdict(list)
    ok = {"approved", "draft"} if include_drafts else {"approved"}
    for i in sorted(items, key=lambda i: (i.status != "approved", i.id)):
        if i.status in ok and fmt in i.formats:
            by_topic[i.topic].append(i)
    return by_topic


def build_plan(items: list[Item], start: date | None = None, days: int | None = None, include_drafts: bool = True) -> dict:
    """One video + one image post per day. Topics follow config/schedule.yaml; within a topic the
    approved items go first. The image post of a day is the video item from about half a plan away,
    so the same lesson never lands twice close together. Pins override the automatic choice."""
    s = settings()
    start = start or datetime.now(ZoneInfo(s["timezone"])).date() + timedelta(days=1)
    days = days or s["plan_days"]
    queues = _queue(items, "short", include_drafts)
    cursor: dict[str, int] = defaultdict(int)
    by_id = {i.id: i for i in items}
    pin = pins()
    repeats = 0
    seq: list[Item | None] = []
    for n in range(days):
        day = start + timedelta(days=n)
        pinned = by_id.get(pin.get(day.isoformat(), {}).get("video"))
        if pinned and pinned.status != "published":
            seq.append(pinned)
            continue
        topic = planner.topic_for(day)
        order = [topic] + sorted((t for t in queues if t != topic), key=lambda t: -len(queues[t]))
        picked = None
        for t in order:
            q = queues.get(t, [])
            if cursor[t] < len(q):
                picked = q[cursor[t]]
                cursor[t] += 1
                break
        if picked is None:  # everything used: start over, and say so
            pool = [i for t in queues for i in queues[t]]
            if pool:
                picked = pool[repeats % len(pool)]
                repeats += 1
        seq.append(picked)
    real = [i for i in seq if i]
    image_pool = [i for i in real if "post" in i.formats]
    shift = max(1, len(seq) // 2)
    used_img: set[str] = set()
    plan = []
    tz = ZoneInfo(s["timezone"])
    hh, mm = (int(x) for x in s["post_time"].split(":"))
    for n, vid in enumerate(seq):
        day = start + timedelta(days=n)
        img = by_id.get(pin.get(day.isoformat(), {}).get("image"))
        if not img and image_pool:
            for k in range(len(seq)):
                cand = seq[(n + shift + k) % len(seq)]
                if cand and "post" in cand.formats and cand is not vid and cand.id not in used_img:
                    img = cand
                    break
            if not img:
                img = next((c for c in image_pool if c is not vid), None)
        if img:
            used_img.add(img.id)
        at = datetime.combine(day, time(hh, mm), tzinfo=tz)
        plan.append({
            "date": day.isoformat(),
            "weekday": config.WEEKDAYS[day.weekday()],
            "video": _slot(vid, at, s["platforms"]["video"], pin.get(day.isoformat(), {}).get("video")),
            "image": _slot(img, at + timedelta(minutes=s["image_offset_minutes"]), s["platforms"]["image"],
                           pin.get(day.isoformat(), {}).get("image")),
        })
    approved = sum(1 for d in plan for k in ("video", "image") if d[k] and d[k]["status"] == "approved")
    total = sum(1 for d in plan for k in ("video", "image") if d[k])
    return {
        "start": start.isoformat(), "days": days, "days_list": plan,
        "unique_videos": len({i.id for i in real}), "repeated_videos": repeats,
        "slots": days * 2, "filled": total, "approved_slots": approved,
        "shortfall": max(0, days - len({i.id for i in real})),
    }


def _slot(item: Item | None, at: datetime, platforms: list[str], pinned) -> dict | None:
    if not item:
        return None
    return {"id": item.id, "status": item.status, "topic": item.topic, "hook": item.hook,
            "at": at.isoformat(timespec="minutes"), "platforms": platforms, "pinned": bool(pinned)}


# ------------------------------------------------------------------ manifest
def manifest(plan: dict, items: list[Item], approved_only: bool = True) -> list[dict]:
    """Rows for a bulk or scheduled upload: one row per platform per post."""
    by_id = {i.id: i for i in items}
    rows = []
    for d in plan["days_list"]:
        for kind in ("video", "image"):
            slot = d[kind]
            if not slot or (approved_only and slot["status"] != "approved"):
                continue
            item = by_id[slot["id"]]
            cap = captions.build(item)
            for p in slot["platforms"]:
                if p == "youtube":
                    title, text = cap["youtube_title"], cap["youtube_description"]
                else:
                    title, text = item.hook, cap[p]
                rows.append({
                    "publish_at": slot["at"], "platform": p, "kind": kind, "item_id": item.id, "topic": item.topic,
                    "file": f"mind-snacks-library/{item.topic}/{item.id}/" + ("short.mp4" if kind == "video" else "post.png"),
                    "title": title, "caption": text, "status": item.status,
                })
    return rows


def manifest_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["publish_at", "platform", "kind", "item_id", "topic", "file", "title", "caption", "status"])
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def upload_batches(rows: list[dict], per_day: int) -> list[dict]:
    """YouTube rows split into daily upload batches (API quota), earliest posts first."""
    yt = sorted((r for r in rows if r["platform"] == "youtube"), key=lambda r: r["publish_at"])
    return [{"batch": n + 1, "items": [r["item_id"] for r in yt[n * per_day:(n + 1) * per_day]]}
            for n in range((len(yt) + per_day - 1) // per_day)]


# ------------------------------------------------------------------ insights
def read_stats() -> list[dict]:
    if not ANALYTICS_FILE.exists():
        return []
    with ANALYTICS_FILE.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def import_stats(text: str, items: list[Item]) -> int:
    """Append rows from CSV text (columns: date, platform, item_id, views, and optionally likes, comments, shares)."""
    known = {i.id for i in items}
    reader = csv.DictReader(io.StringIO(text))
    missing = {"item_id", "views"} - set(reader.fieldnames or [])
    if missing:
        raise ManagerError("stats CSV needs columns: item_id, views (optional: date, platform, likes, comments, shares)")
    rows = []
    for n, r in enumerate(reader, start=2):
        if r["item_id"] not in known:
            raise ManagerError(f"row {n}: unknown item_id '{r['item_id']}'")
        try:
            rows.append({c: (r.get(c) or "").strip() for c in STAT_COLUMNS} | {"views": int(r["views"] or 0)})
        except ValueError:
            raise ManagerError(f"row {n}: views must be a number") from None
    existing = read_stats()
    ANALYTICS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with ANALYTICS_FILE.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=STAT_COLUMNS)
        w.writeheader()
        w.writerows(existing + rows)
    return len(rows)


def insights(items: list[Item], batch: int = 30) -> dict:
    """Which topics and subtopics earn the most views per post, and how to split the next batch.

    Needs real view counts; with none it says so instead of guessing. Topics with only one or two
    measured posts are shrunk toward the average so one lucky post cannot take over the plan."""
    by_id = {i.id: i for i in items}
    views_by_item: dict[str, int] = defaultdict(int)
    for r in read_stats():
        if r["item_id"] in by_id:
            views_by_item[r["item_id"]] += int(float(r.get("views") or 0))
    topics = config.brand()["topics"]
    if not views_by_item:
        return {"has_data": False, "topics": [], "subtopics": [], "next_batch": [],
                "note": "No view data yet. Once videos are live, import views (Insights tab) and this will rank topics."}
    avg = sum(views_by_item.values()) / len(views_by_item)
    K = 3  # pseudo-posts at the average
    rows = []
    for t in topics:
        vs = [v for i, v in views_by_item.items() if by_id[i].topic == t]
        score = (sum(vs) + K * avg) / (len(vs) + K)
        rows.append({"topic": t, "label": topics[t]["label"], "posts": len(vs), "views": sum(vs),
                     "avg_views": round(sum(vs) / len(vs)) if vs else 0, "score": round(score)})
    sub: dict[tuple[str, str], list[int]] = defaultdict(list)
    for i, v in views_by_item.items():
        sub[(by_id[i].topic, by_id[i].subtopic)].append(v)
    subs = sorted(({"topic": t, "subtopic": s, "posts": len(v), "avg_views": round(sum(v) / len(v))}
                   for (t, s), v in sub.items()), key=lambda r: -r["avg_views"])
    total = sum(r["score"] for r in rows) or 1
    for r in rows:
        r["suggested_new"] = round(batch * r["score"] / total)
    rows.sort(key=lambda r: -r["score"])
    return {"has_data": True, "topics": rows, "subtopics": subs[:10], "batch": batch,
            "next_batch": [{"topic": r["topic"], "count": r["suggested_new"]} for r in rows if r["suggested_new"]],
            "note": f"Based on {len(views_by_item)} measured posts. Ask Claude to research sourced facts for the top topics."}


# ------------------------------------------------------------------ changes
def apply_changes(changes: list[dict]) -> list[str]:
    """Apply a list of owner decisions (from the UI). All-or-nothing validation first."""
    items = content.load_all()
    by_id = {i.id: i for i in items}
    done: list[str] = []
    for c in changes:  # validate
        op = c.get("op")
        if op in ("approve", "unapprove"):
            for x in c.get("ids", []):
                if x not in by_id:
                    raise ManagerError(f"unknown item {x}")
        elif op not in ("playlist_save", "playlist_delete", "pin", "settings"):
            raise ManagerError(f"unknown change '{op}'")
    for c in changes:
        op = c["op"]
        if op == "approve":
            ids = [x for x in c["ids"] if by_id[x].status == "draft"]
            done += [f"approved {x}" for x in content.approve(items, ids)]
        elif op == "unapprove":
            for x in c["ids"]:
                if by_id[x].status == "approved":
                    by_id[x].data["status"] = "draft"
                    by_id[x].save()
                    done.append(f"moved {x} back to draft")
        elif op == "playlist_save":
            save_playlist(c["playlist"])
            done.append(f"saved playlist {c['playlist'].get('id')}")
        elif op == "playlist_delete":
            delete_playlist(c["id"])
            done.append(f"deleted playlist {c['id']}")
        elif op == "pin":
            set_pin(c["date"], c["kind"], c.get("item_id"), items)
            done.append(f"pinned {c['date']} {c['kind']}")
        elif op == "settings":
            save_settings(c["settings"])
            done.append("saved settings")
    return done


# ------------------------------------------------------------------ snapshot
def snapshot(include_drafts: bool = True) -> dict:
    items = content.load_all()
    b = config.brand()
    pls = playlists()
    member_of: dict[str, list[str]] = defaultdict(list)
    for pl in pls:
        for x in playlist_members(pl, items):
            member_of[x].append(pl["id"])
    stats: dict[str, int] = defaultdict(int)
    for r in read_stats():
        stats[r["item_id"]] += int(float(r.get("views") or 0))
    plan = build_plan(items, include_drafts=include_drafts)
    return {
        "brand": {"name": b["brand"]["name"], "handle": b["brand"]["handle"], "tagline": b["brand"].get("tagline", ""),
                  "colors": b["colors"]},
        "topics": {k: {"label": v["label"], "accent": v["accent"], "gradient": v["gradient"]} for k, v in b["topics"].items()},
        "items": [{"id": i.id, "topic": i.topic, "subtopic": i.subtopic, "hook": i.hook, "points": i.points,
                   "sources": i.sources, "tags": i.tags, "formats": i.formats, "status": i.status,
                   "question": i.question, "playlists": member_of.get(i.id, []), "views": stats.get(i.id, 0)}
                  for i in items],
        "playlists": [{**pl, "members": playlist_members(pl, items)} for pl in pls],
        "plan": plan,
        "insights": insights(items),
        "settings": settings(),
        "batches": upload_batches(manifest(plan, items), settings()["upload_batch_per_day"]),
    }
