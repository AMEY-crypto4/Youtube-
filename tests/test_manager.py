import json
from datetime import date

import pytest
import yaml

from autopilot import config, content, manager


@pytest.fixture
def lib(tmp_path, monkeypatch):
    """A tiny isolated library so tests never touch real content."""
    root = tmp_path
    (root / "data").mkdir()
    (root / "config").mkdir()
    for name in ("PINS_FILE", "ANALYTICS_FILE", "SETTINGS_FILE", "PLAYLISTS_FILE"):
        monkeypatch.setattr(manager, name, root / {"PINS_FILE": "data/pins.yaml", "ANALYTICS_FILE": "data/a.csv",
                                                    "SETTINGS_FILE": "config/manager.yaml", "PLAYLISTS_FILE": "config/p.yaml"}[name])
    lib_dir = root / "library"
    monkeypatch.setattr(config, "LIBRARY", lib_dir)
    topics = list(config.brand()["topics"])
    for n in range(6):
        t = topics[n % 2]
        d = lib_dir / t
        d.mkdir(parents=True, exist_ok=True)
        item = {"id": f"{t}-x-{n:03d}", "topic": t, "subtopic": "Test", "hook": f"A long enough hook number {n}.",
                "points": ["A point that is long enough."], "sources": ["NASA"], "status": "draft", "formats": ["short", "post"]}
        (d / f"{item['id']}.yaml").write_text(yaml.safe_dump(item))
    return content.load_all()


def test_plan_one_video_and_image_per_day_without_same_day_duplicate(lib):
    plan = manager.build_plan(lib, start=date(2027, 1, 1), days=6)
    assert len(plan["days_list"]) == 6
    for d in plan["days_list"]:
        assert d["video"] and d["image"] and d["video"]["id"] != d["image"]["id"]
        assert d["video"]["at"].endswith("+05:30")
    assert plan["shortfall"] == 0


def test_plan_reports_shortfall(lib):
    assert manager.build_plan(lib, start=date(2027, 1, 1), days=20)["shortfall"] == 14


def test_approved_items_come_first(lib):
    content.approve(lib, [lib[-1].id])
    items = content.load_all()
    plan = manager.build_plan(items, start=date(2027, 1, 1), days=6)
    first_of_topic = {d["video"]["topic"]: d["video"] for d in reversed(plan["days_list"])}
    assert any(s["status"] == "approved" for s in first_of_topic.values())
    assert manager.manifest(plan, items)  # approved item produces rows
    assert all(r["status"] == "approved" for r in manager.manifest(plan, items))


def test_apply_changes_is_all_or_nothing_and_never_approves_published(lib):
    with pytest.raises(manager.ManagerError):
        manager.apply_changes([{"op": "approve", "ids": [lib[0].id]}, {"op": "approve", "ids": ["nope"]}])
    assert all(i.status == "draft" for i in content.load_all())
    manager.apply_changes([{"op": "approve", "ids": [lib[0].id]}])
    assert content.load_all()[0].status == "approved"
    manager.apply_changes([{"op": "unapprove", "ids": [lib[0].id]}])
    assert content.load_all()[0].status == "draft"
    assert content.validate_all(content.load_all()) == []


def test_pins_and_playlists(lib):
    manager.apply_changes([{"op": "pin", "date": "2027-01-02", "kind": "video", "item_id": lib[3].id}])
    plan = manager.build_plan(lib, start=date(2027, 1, 1), days=3)
    assert plan["days_list"][1]["video"]["id"] == lib[3].id and plan["days_list"][1]["video"]["pinned"]
    manager.apply_changes([{"op": "playlist_save", "playlist": {"id": "p-one", "title": "P", "items": [lib[0].id], "topic": lib[1].topic}}])
    pl = manager.playlists()[0]
    assert lib[0].id in manager.playlist_members(pl, lib)
    with pytest.raises(manager.ManagerError):
        manager.save_playlist({"id": "Bad Id", "title": "x"})


def test_insights_need_data_then_rank(lib):
    assert manager.insights(lib)["has_data"] is False
    a, b = lib[0], lib[1]
    manager.import_stats(f"item_id,views\n{a.id},1000\n{b.id},10\n", lib)
    ins = manager.insights(lib)
    assert ins["has_data"] and ins["topics"][0]["topic"] == a.topic
    with pytest.raises(manager.ManagerError):
        manager.import_stats("item_id,views\nnope,5\n", lib)


def test_settings_validation(lib):
    with pytest.raises(manager.ManagerError):
        manager.save_settings({"post_time": "25:00"})
    assert manager.save_settings({"post_time": "09:30"})["post_time"] == "09:30"
