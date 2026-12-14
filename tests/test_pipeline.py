import json
import shutil
from datetime import date
from pathlib import Path

import pytest

from autopilot import captions, config, content, outbox, planner, render_image


def _item(**over):
    data = {
        "id": "facts-test-001", "topic": "facts", "subtopic": "Space",
        "hook": "A test hook that is long enough.", "points": ["Point number one is here.", "Point number two is here."],
        "sources": ["Test source"], "question": "Is this a good test question?", "status": "approved",
    }
    data.update(over)
    return content.Item(data=data, path=Path("/tmp/facts-test-001.yaml"))


def test_brand_kit_is_valid():
    assert config.check_brand() == []


def test_library_items_all_validate():
    assert content.validate_all() == []


def test_validation_catches_problems(tmp_path):
    lib = tmp_path / "facts"
    lib.mkdir()
    bad = _item(id="facts-bad-001", sources=[], hook="short")
    bad.path = lib / "facts-bad-001.yaml"
    bad.save()
    problems = content.validate_all(content.load_all(tmp_path))
    text = " ".join(problems)
    assert "requires at least one source" in text
    assert "hook" in text


def test_topic_rotation_follows_schedule():
    assert planner.topic_for(date(2026, 12, 14)) == "facts"        # Monday
    assert planner.topic_for(date(2026, 12, 15)) == "psychology"   # Tuesday


def test_pick_next_prefers_scheduled_topic_then_falls_back():
    facts = _item(id="facts-a-001")
    psych = _item(id="psychology-a-001", topic="psychology")
    draft = _item(id="facts-b-001", status="draft")
    monday, tuesday = date(2026, 12, 14), date(2026, 12, 15)
    assert planner.pick_next([facts, psych, draft], monday).id == "facts-a-001"
    assert planner.pick_next([facts, psych, draft], tuesday).id == "psychology-a-001"
    # nothing approved for money on Thursday -> falls back instead of skipping the day
    assert planner.pick_next([facts], date(2026, 12, 17)).id == "facts-a-001"
    assert planner.pick_next([draft], monday) is None


def test_runway_counts_only_approved():
    r = planner.runway([_item(id="facts-a-001"), _item(id="facts-b-001"), _item(id="facts-c-001", status="draft")])
    assert r["topics"]["facts"]["approved"] == 2
    assert r["topics"]["facts"]["days"] == 7.0  # 2 approved / 2 per week * 7
    assert r["days"] == 0.0  # other topics are empty


def test_captions_respect_platform_limits():
    for item in content.load_all():
        c = captions.build(item)
        assert len(c["youtube_title"]) <= 100
        t = captions.text_posts(item)
        assert len(t["threads"]) <= 500, item.id
        assert item.hook in t["threads"]
        disclaimer = config.topic_cfg(item.topic)["disclaimer"]
        if disclaimer:
            assert disclaimer in t["threads"], f"{item.id}: disclaimer missing on Threads"
            assert disclaimer in t["facebook"]


def test_post_and_carousel_render_correct_size(tmp_path):
    from PIL import Image
    item = _item(sources=["Source with a really long title " * 6])
    post = render_image.render_post(item, tmp_path / "post.png")
    assert Image.open(post).size == (1080, 1350)
    slides = render_image.render_carousel(item, tmp_path / "car")
    assert len(slides) == len(item.points) + 2
    assert all(Image.open(s).size == (1080, 1350) for s in slides)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_short_renders_to_1080x1920(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "OUT_DIR", tmp_path)
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")
    out = outbox.build(_item(), date(2026, 12, 14), backend="silent")
    import subprocess
    probe = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(out / "short.mp4")]).decode().strip()
    assert probe == "1080,1920"
    assert (out / "captions.json").exists() and (out / "text-posts.json").exists() and (out / "post.png").exists()
