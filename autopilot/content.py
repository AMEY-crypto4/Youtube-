"""The content library: YAML files, one per post, validated against content/schema.json."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import yaml
from jsonschema import Draft7Validator

from . import config

DEFAULT_FORMATS = ["short", "post", "text"]
STATUSES = ["draft", "approved", "published", "failed"]


@dataclass
class Item:
    data: dict
    path: Path

    @property
    def id(self) -> str:
        return self.data["id"]

    @property
    def topic(self) -> str:
        return self.data["topic"]

    @property
    def status(self) -> str:
        return self.data["status"]

    @property
    def hook(self) -> str:
        return self.data["hook"]

    @property
    def points(self) -> list[str]:
        return self.data["points"]

    @property
    def subtopic(self) -> str:
        return self.data["subtopic"]

    @property
    def sources(self) -> list[str]:
        return self.data.get("sources", [])

    @property
    def tags(self) -> list[str]:
        return self.data.get("tags", [])

    @property
    def question(self) -> str:
        return self.data.get("question", "")

    @property
    def formats(self) -> list[str]:
        return self.data.get("formats", DEFAULT_FORMATS)

    def save(self) -> None:
        self.path.write_text(
            yaml.safe_dump(self.data, sort_keys=False, allow_unicode=True, width=100),
            encoding="utf-8",
        )


def load_all(library: Path | None = None) -> list[Item]:
    library = library or config.LIBRARY
    items = []
    for path in sorted(library.rglob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        items.append(Item(data=data, path=path))
    return items


def validate_all(items: list[Item] | None = None) -> list[str]:
    """Validate every item. Returns human-readable problems (empty list = all good)."""
    items = items if items is not None else load_all()
    schema = json.loads(config.SCHEMA_FILE.read_text(encoding="utf-8"))
    validator = Draft7Validator(schema)
    topics = config.brand()["topics"]
    problems: list[str] = []
    seen: dict[str, Path] = {}
    for item in items:
        where = item.path.name
        for err in validator.iter_errors(item.data):
            loc = ".".join(str(p) for p in err.path) or "item"
            problems.append(f"{where}: {loc}: {err.message}")
        topic = item.data.get("topic")
        if topic not in topics:
            problems.append(f"{where}: unknown topic '{topic}' (valid: {', '.join(topics)})")
        elif topics[topic]["requires_sources"] and not item.data.get("sources"):
            problems.append(f"{where}: topic '{topic}' requires at least one source")
        if item.path.parent.name != topic:
            problems.append(f"{where}: lives in folder '{item.path.parent.name}' but topic is '{topic}'")
        if item.path.stem != item.data.get("id"):
            problems.append(f"{where}: filename must match id '{item.data.get('id')}'")
        if item.id in seen:
            problems.append(f"{where}: duplicate id (also {seen[item.id].name})")
        seen[item.id] = item.path
    return problems


def spoken_words(item: Item) -> int:
    return len(" ".join([item.hook, *item.points]).split())


def approve(items: list[Item], ids: list[str] | None = None) -> list[str]:
    """Mark drafts as approved. ids=None approves every draft."""
    changed = []
    for item in items:
        if item.status != "draft":
            continue
        if ids is None or item.id in ids:
            item.data["status"] = "approved"
            item.save()
            changed.append(item.id)
    return changed
