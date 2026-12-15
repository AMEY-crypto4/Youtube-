import yaml

from autopilot import factbank

DOC = {
    "topic": "facts", "subtopic": "Space",
    "sources": [{"id": "nasa-x", "name": "NASA: X", "url": "https://science.nasa.gov/x/", "type": "official"}],
    "facts": [{"claim": "A brand new researched claim for tests.", "details": ["First detail line.", "Second detail line."],
               "sources": ["nasa-x"], "tags": ["t"]}],
}


def run(doc):
    return factbank.import_research(doc, facts=[], sources={}, day="2026-12-15")


def test_valid_import_is_unreviewed():
    by_file, new_sources, problems = run(DOC)
    assert not problems and "nasa-x" in new_sources
    entry = by_file["facts/space.yaml"][0]
    assert entry["review"] == "unreviewed" and entry["origin"] == "claude-research"
    assert entry["id"].startswith("facts-a-brand-new")


def test_rejects_bad_input():
    bad = dict(DOC, topic="nope")
    assert run(bad)[2]
    nolink = dict(DOC, sources=[{"id": "s", "name": "S", "type": "official"}], facts=[dict(DOC["facts"][0], sources=["s"])])
    assert any("link" in p for p in run(nolink)[2])
    unknown = dict(DOC, facts=[dict(DOC["facts"][0], sources=["ghost"])])
    assert any("ghost" in p for p in run(unknown)[2])
    short = dict(DOC, facts=[dict(DOC["facts"][0], details=["x"])])
    assert run(short)[2]


def test_duplicate_claim_rejected():
    by_file, _, _ = run(DOC)
    fact = factbank.Fact(data=by_file["facts/space.yaml"][0], topic="facts", subtopic="Space", path=factbank.FACTS_DIR / "facts" / "space.yaml")
    _, _, problems = factbank.import_research(DOC, facts=[fact], sources={}, day="")
    assert any("duplicate" in p for p in problems)


def test_write_import(tmp_path, monkeypatch):
    monkeypatch.setattr(factbank, "FACTS_DIR", tmp_path)
    monkeypatch.setattr(factbank, "SOURCES_FILE", tmp_path / "sources.yaml")
    by_file, new_sources, problems = run(DOC)
    assert not problems
    paths = factbank.write_import(DOC, by_file, new_sources)
    assert yaml.safe_load(paths[0].read_text())["facts"][0]["review"] == "unreviewed"
    assert "nasa-x" in yaml.safe_load((tmp_path / "sources.yaml").read_text())
    assert len(factbank.load_facts(tmp_path)) == 1  # the written file loads back as a fact
