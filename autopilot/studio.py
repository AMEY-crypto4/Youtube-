"""Studio: bulk tools for creating, editing, re-rendering and previewing content.

Safety rules baked in:
* Imported items are always `status: draft`; a `status` column is ignored.
* Bulk edits can never change `status`, `id` or `topic` (only the owner approves).
* Every change is validated against the schema before anything is written, so a
  bad row means nothing is saved. Use dry_run to see what would change.
"""
from __future__ import annotations

import csv
import html
import json
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from . import config, content, outbox, render_image
from .content import Item

LIST_SEP = "|"
SCALAR_FIELDS = ("subtopic", "hook", "question", "notes")
LIST_FIELDS = ("points", "sources", "tags", "formats")
PROTECTED = ("id", "topic", "status", "published_on", "youtube_video_id")


class StudioError(Exception):
    pass


# ---------------------------------------------------------------- selection
@dataclass
class Selector:
    ids: list[str] | None = None
    topic: str | None = None
    status: str | None = None
    tag: str | None = None
    match: str | None = None  # case-insensitive substring of hook
    any_status: bool = False  # allow editing non-draft items

    def pick(self, items: list[Item]) -> list[Item]:
        out = []
        for i in items:
            if self.ids is not None and i.id not in self.ids:
                continue
            if self.topic and i.topic != self.topic:
                continue
            if self.status and i.status != self.status:
                continue
            if self.tag and self.tag not in i.tags:
                continue
            if self.match and self.match.lower() not in i.hook.lower():
                continue
            out.append(i)
        return out


# ------------------------------------------------------------------- import
def _split(value) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return [p.strip() for p in str(value or "").split(LIST_SEP) if p.strip()]


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower()) or "item"


def read_rows(path: Path) -> list[dict]:
    if path.suffix.lower() == ".json":
        rows = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(rows, list):
            raise StudioError("JSON import must be a list of objects")
        return rows
    if path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))
    raise StudioError("import file must be .csv or .json")


def row_to_data(row: dict) -> dict:
    """CSV/JSON row -> item dict. points via `points` ("a|b") or point1..point5."""
    points = _split(row.get("points", ""))
    for n in range(1, 6):
        points += _split(row.get(f"point{n}", ""))
    data: dict = {
        "id": (row.get("id") or "").strip(),
        "topic": (row.get("topic") or "").strip(),
        "subtopic": (row.get("subtopic") or "").strip(),
        "hook": (row.get("hook") or "").strip(),
        "points": points,
    }
    for key in ("sources", "tags", "formats"):
        vals = _split(row.get(key, ""))
        if vals:
            data[key] = vals
    for key in ("question", "notes"):
        if (row.get(key) or "").strip():
            data[key] = row[key].strip()
    data["status"] = "draft"  # always, whatever the file says
    return data


def _next_id(topic: str, subtopic: str, taken: set[str]) -> str:
    base = f"{topic}-{_slug(subtopic)}"
    n = 1
    while f"{base}-{n:03d}" in taken:
        n += 1
    return f"{base}-{n:03d}"


def import_items(path: Path, library: Path | None = None, dry_run: bool = False) -> list[Item]:
    """Create draft items from a CSV/JSON file. All-or-nothing."""
    library = library or config.LIBRARY
    existing = content.load_all(library)
    taken = {i.id for i in existing}
    new: list[Item] = []
    for row in read_rows(path):
        data = row_to_data(row)
        if not data["id"]:
            data["id"] = _next_id(data["topic"], data["subtopic"], taken)
        if data["id"] in taken:
            raise StudioError(f"id already exists: {data['id']}")
        taken.add(data["id"])
        new.append(Item(data=data, path=library / data["topic"] / f"{data['id']}.yaml"))
    problems = content.validate_all(existing + new)
    if problems:
        raise StudioError("import rejected, nothing written:\n" + "\n".join(problems))
    if not dry_run:
        for item in new:
            item.path.parent.mkdir(parents=True, exist_ok=True)
            item.save()
    return new


# ------------------------------------------------------------------- export
EXPORT_COLUMNS = ["id", "topic", "subtopic", "hook", "points", "sources", "tags", "formats", "question", "status"]


def export_items(items: list[Item], out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = [
        {
            **{k: i.data.get(k, "") for k in EXPORT_COLUMNS},
            "points": LIST_SEP.join(i.points),
            "sources": LIST_SEP.join(i.sources),
            "tags": LIST_SEP.join(i.tags),
            "formats": LIST_SEP.join(i.data.get("formats", [])),
        }
        for i in items
    ]
    if out.suffix.lower() == ".json":
        out.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    else:
        with out.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=EXPORT_COLUMNS)
            w.writeheader()
            w.writerows(rows)
    return out


# --------------------------------------------------------------------- edit
@dataclass
class Edit:
    set_fields: dict[str, str] | None = None
    add_tags: list[str] | None = None
    remove_tags: list[str] | None = None
    add_sources: list[str] | None = None
    remove_sources: list[str] | None = None
    set_formats: list[str] | None = None
    find: str | None = None  # find/replace inside hook and points
    replace: str | None = None


def apply_edit(item: Item, edit: Edit) -> dict:
    """Return a modified copy of item.data (does not touch the item)."""
    d = yaml.safe_load(yaml.safe_dump(item.data))
    for k, v in (edit.set_fields or {}).items():
        if k in PROTECTED:
            raise StudioError(f"field '{k}' cannot be bulk edited")
        if k not in SCALAR_FIELDS:
            raise StudioError(f"unknown field '{k}' (allowed: {', '.join(SCALAR_FIELDS)})")
        d[k] = v
    if edit.add_tags or edit.remove_tags:
        tags = [t for t in d.get("tags", []) if t not in (edit.remove_tags or [])]
        tags += [t for t in (edit.add_tags or []) if t not in tags]
        d["tags"] = tags
    if edit.add_sources or edit.remove_sources:
        src = [s for s in d.get("sources", []) if s not in (edit.remove_sources or [])]
        src += [s for s in (edit.add_sources or []) if s not in src]
        d["sources"] = src
    if edit.set_formats is not None:
        d["formats"] = edit.set_formats
    if edit.find:
        d["hook"] = d["hook"].replace(edit.find, edit.replace or "")
        d["points"] = [p.replace(edit.find, edit.replace or "") for p in d["points"]]
    for key in ("tags", "sources"):
        if key in d and not d[key]:
            del d[key]
    return d


def bulk_edit(sel: Selector, edit: Edit, library: Path | None = None, dry_run: bool = False) -> list[tuple[str, dict]]:
    """Apply an edit to every selected item. Returns [(id, changed-fields)]. All-or-nothing."""
    all_items = content.load_all(library)
    chosen = sel.pick(all_items)
    if not sel.any_status:
        chosen = [i for i in chosen if i.status == "draft"]
    if not chosen:
        raise StudioError("no items matched (drafts only unless --any-status)")
    changes, updated = [], []
    for item in chosen:
        new = apply_edit(item, edit)
        diff = {k: new.get(k) for k in set(new) | set(item.data) if new.get(k) != item.data.get(k)}
        if diff:
            changes.append((item.id, diff))
            updated.append(Item(data=new, path=item.path))
    problems = content.validate_all(updated)
    if problems:
        raise StudioError("edit rejected, nothing written:\n" + "\n".join(problems))
    if not dry_run:
        for item in updated:
            item.save()
    return changes


# ------------------------------------------------------- render and preview
def bulk_render(items: list[Item], day, backend: str = "silent", formats: list[str] | None = None) -> list[Path]:
    return [outbox.build(i, day, backend=backend, formats=formats) for i in items]


def preview(items: list[Item], out_dir: Path) -> Path:
    """Render every item's post image and write an HTML contact sheet (index.html)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cards = []
    for i in items:
        img = render_image.render_post(i, out_dir / f"{i.id}.png")
        cards.append(
            f'<figure><img src="{html.escape(img.name)}" loading="lazy" width="270">'
            f"<figcaption><b>{html.escape(i.id)}</b><br>{html.escape(i.status)}"
            f" &middot; {html.escape(i.hook)}</figcaption></figure>"
        )
    page = (
        "<!doctype html><meta charset=utf-8><title>Studio preview</title>"
        "<style>body{font:14px sans-serif;background:#111;color:#eee;display:flex;flex-wrap:wrap;gap:16px;padding:16px}"
        "figure{margin:0;width:270px}img{border-radius:8px}</style>" + "".join(cards)
    )
    index = out_dir / "index.html"
    index.write_text(page, encoding="utf-8")
    return index
