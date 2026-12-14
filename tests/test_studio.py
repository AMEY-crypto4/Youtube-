import csv
import json
from datetime import date

import pytest

from autopilot import cli, content, studio

HOOK = "A bulk imported hook long enough."
P1, P2 = "First point is long enough.", "Second point is long enough."


def _row(**over):
    row = {"topic": "facts", "subtopic": "Space", "hook": HOOK, "point1": P1, "point2": P2,
           "sources": "NASA|ESA", "tags": "space|bulk", "question": "Is this a fine test question?"}
    row.update(over)
    return row


def _csv(path, rows):
    cols = sorted({k for r in rows for k in r})
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    return path


def test_import_creates_drafts_and_ignores_status(tmp_path):
    f = _csv(tmp_path / "in.csv", [_row(status="approved"), _row(hook="Another hook that is long enough.")])
    lib = tmp_path / "lib"
    new = studio.import_items(f, library=lib)
    assert [i.id for i in new] == ["facts-space-001", "facts-space-002"]
    assert all(i.status == "draft" for i in content.load_all(lib))
    assert content.load_all(lib)[0].sources == ["NASA", "ESA"]


def test_import_is_all_or_nothing(tmp_path):
    f = _csv(tmp_path / "in.csv", [_row(), _row(hook="short")])
    lib = tmp_path / "lib"
    with pytest.raises(studio.StudioError):
        studio.import_items(f, library=lib)
    assert not lib.exists()


def test_import_json_and_dry_run(tmp_path):
    f = tmp_path / "in.json"
    f.write_text(json.dumps([{**_row(), "points": [P1, P2], "id": "facts-json-001"}]))
    lib = tmp_path / "lib"
    studio.import_items(f, library=lib, dry_run=True)
    assert not lib.exists()
    studio.import_items(f, library=lib)
    assert (lib / "facts" / "facts-json-001.yaml").exists()


def test_import_rejects_duplicate_id(tmp_path):
    lib = tmp_path / "lib"
    f = _csv(tmp_path / "in.csv", [_row(id="facts-dup-001")])
    studio.import_items(f, library=lib)
    with pytest.raises(studio.StudioError):
        studio.import_items(f, library=lib)


def _lib(tmp_path):
    lib = tmp_path / "lib"
    studio.import_items(_csv(tmp_path / "in.csv", [_row(), _row(hook="Another hook that is long enough.")]), library=lib)
    return lib


def test_bulk_edit_tags_sources_and_find_replace(tmp_path):
    lib = _lib(tmp_path)
    edit = studio.Edit(add_tags=["new"], remove_tags=["bulk"], add_sources=["JPL"], find="long enough", replace="long and clear")
    changes = studio.bulk_edit(studio.Selector(topic="facts"), edit, library=lib)
    assert len(changes) == 2
    first = content.load_all(lib)[0]
    assert first.tags == ["space", "new"] and "JPL" in first.sources and "long and clear" in first.hook


def test_bulk_edit_cannot_touch_status_and_skips_non_drafts(tmp_path):
    lib = _lib(tmp_path)
    with pytest.raises(studio.StudioError):
        studio.bulk_edit(studio.Selector(), studio.Edit(set_fields={"status": "approved"}), library=lib)
    items = content.load_all(lib)
    items[0].data["status"] = "approved"
    items[0].save()
    changes = studio.bulk_edit(studio.Selector(), studio.Edit(add_tags=["x"]), library=lib)
    assert [c[0] for c in changes] == [items[1].id]


def test_bulk_edit_validation_failure_writes_nothing(tmp_path):
    lib = _lib(tmp_path)
    before = [i.path.read_text() for i in content.load_all(lib)]
    with pytest.raises(studio.StudioError):
        studio.bulk_edit(studio.Selector(), studio.Edit(set_fields={"hook": "short"}), library=lib)
    assert [i.path.read_text() for i in content.load_all(lib)] == before


def test_bulk_edit_dry_run(tmp_path):
    lib = _lib(tmp_path)
    before = [i.path.read_text() for i in content.load_all(lib)]
    changes = studio.bulk_edit(studio.Selector(), studio.Edit(add_tags=["x"]), library=lib, dry_run=True)
    assert len(changes) == 2
    assert [i.path.read_text() for i in content.load_all(lib)] == before


def test_export_roundtrip(tmp_path):
    lib = _lib(tmp_path)
    out = studio.export_items(content.load_all(lib), tmp_path / "out.csv")
    rows = list(csv.DictReader(out.open()))
    assert rows[0]["points"] == f"{P1}|{P2}" and len(rows) == 2


def test_preview_and_render_silent(tmp_path, monkeypatch):
    lib = _lib(tmp_path)
    items = content.load_all(lib)
    index = studio.preview(items, tmp_path / "prev")
    assert index.exists() and (tmp_path / "prev" / f"{items[0].id}.png").exists()
    from autopilot import config
    monkeypatch.setattr(config, "OUT_DIR", tmp_path / "out")
    outs = studio.bulk_render(items[:1], date(2026, 1, 1), backend="silent", formats=["post", "text"])
    assert outs[0].exists()


def test_cli_studio_edit_dry_run(capsys):
    rc = cli.main(["studio", "edit", "--topic", "facts", "--add-tag", "zzz", "--dry-run"])
    assert rc == 0
    assert "would change" in capsys.readouterr().out
