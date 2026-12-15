"""The fact bank: a store of sourced facts per topic and subtopic.

Layout (see docs/FACTBANK.md):
  content/facts/sources.yaml                 registry of every source, keyed by id
  content/facts/<topic>/<subtopic>.yaml      facts that cite sources by id

Drafts in content/library are generated from facts (`python -m autopilot facts draft`),
so every post inherits the facts' sources.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import config

FACTS_DIR = config.ROOT / "content" / "facts"
SOURCES_FILE = FACTS_DIR / "sources.yaml"
SOURCE_TYPES = ["official", "encyclopedia", "journal", "primary", "book", "other"]
MAX_HOOK = 90
MAX_POINT = 170


@dataclass
class Fact:
    data: dict
    topic: str
    subtopic: str
    path: Path

    @property
    def id(self) -> str:
        return self.data["id"]

    @property
    def claim(self) -> str:
        return self.data["claim"]

    @property
    def details(self) -> list[str]:
        return self.data.get("details", [])

    @property
    def source_ids(self) -> list[str]:
        return self.data.get("sources", [])

    @property
    def tags(self) -> list[str]:
        return self.data.get("tags", [])


def load_sources(path: Path | None = None) -> dict[str, dict]:
    path = path or SOURCES_FILE
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def load_facts(root: Path | None = None) -> list[Fact]:
    root = root or FACTS_DIR
    facts = []
    for path in sorted(root.rglob("*.yaml")):
        if path.name == "sources.yaml" or any(part.startswith("_") for part in path.relative_to(root).parts):
            continue  # `_inbox/` holds unreviewed candidates; they are not part of the bank
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for raw in doc.get("facts", []):
            facts.append(Fact(data=raw, topic=doc.get("topic", ""), subtopic=doc.get("subtopic", ""), path=path))
    return facts


def validate(facts: list[Fact] | None = None, sources: dict[str, dict] | None = None) -> list[str]:
    facts = facts if facts is not None else load_facts()
    sources = sources if sources is not None else load_sources()
    topics = config.brand()["topics"]
    problems: list[str] = []
    for sid, s in sources.items():
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", sid):
            problems.append(f"sources: bad id '{sid}'")
        if not s.get("name"):
            problems.append(f"sources: {sid}: missing name")
        if s.get("type") not in SOURCE_TYPES:
            problems.append(f"sources: {sid}: type must be one of {SOURCE_TYPES}")
        url = s.get("url")
        if url is not None and not str(url).startswith(("https://", "http://")):
            problems.append(f"sources: {sid}: url must start with http(s)://")
    seen: dict[str, Path] = {}
    for f in facts:
        where = f"{f.path.parent.name}/{f.path.name}: {f.data.get('id', '?')}"
        for key in ("id", "claim"):
            if not f.data.get(key):
                problems.append(f"{where}: missing '{key}'")
        if not f.data.get("id"):
            continue
        if f.topic not in topics:
            problems.append(f"{where}: unknown topic '{f.topic}'")
        if f.path.parent.name != f.topic:
            problems.append(f"{where}: file is in folder '{f.path.parent.name}' but topic is '{f.topic}'")
        if f.id in seen:
            problems.append(f"{where}: duplicate fact id (also in {seen[f.id].name})")
        seen[f.id] = f.path
        if not f.details:
            problems.append(f"{where}: needs at least one detail line")
        if len(f.details) > 5:
            problems.append(f"{where}: at most 5 detail lines")
        for d in f.details:
            if not 8 <= len(d) <= MAX_POINT:
                problems.append(f"{where}: detail must be 8-{MAX_POINT} characters: '{d[:40]}...'")
        for sid in f.source_ids:
            if sid not in sources:
                problems.append(f"{where}: unknown source id '{sid}'")
        if topics.get(f.topic, {}).get("requires_sources") and not f.source_ids:
            problems.append(f"{where}: topic '{f.topic}' requires at least one source")
    return problems


def coverage_warnings(facts: list[Fact], sources: dict[str, dict]) -> list[str]:
    """Soft checks: single-sourced facts, facts with no link, unverified links."""
    out = []
    for f in facts:
        if f.topic != "ai-tools" and len(f.source_ids) < 2:
            out.append(f"{f.id}: only {len(f.source_ids)} source(s); aim for 2+")
        if not any(sources.get(s, {}).get("url") for s in f.source_ids):
            out.append(f"{f.id}: no source has a link")
    return out


def stats(facts: list[Fact], sources: dict[str, dict]) -> dict:
    by: dict[str, dict[str, int]] = {}
    for f in facts:
        by.setdefault(f.topic, {}).setdefault(f.subtopic, 0)
        by[f.topic][f.subtopic] += 1
    verified = sum(1 for s in sources.values() if s.get("verified_on"))
    with_url = sum(1 for s in sources.values() if s.get("url"))
    return {"by": by, "sources": len(sources), "with_url": with_url, "verified": verified}


def used_fact_ids(library: Path | None = None) -> set[str]:
    """Fact ids already turned into drafts (recorded in each item's `fact_ids`)."""
    used: set[str] = set()
    for path in (library or config.LIBRARY).rglob("*.yaml"):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        used.update(data.get("fact_ids", []))
    return used


def make_draft(fact: Fact, sources: dict[str, dict], number: int) -> dict:
    """Build a content-library item (always a draft) from one fact."""
    names = [sources[s]["name"] for s in fact.source_ids]
    base = re.sub(r"[^a-z0-9]+", "-", fact.subtopic.lower()).strip("-")
    item = {
        "id": f"{fact.topic}-{base}-{number:03d}",
        "topic": fact.topic,
        "subtopic": fact.subtopic[:24],
        "hook": fact.data.get("hook", fact.claim),
        "points": fact.details,
        "sources": names,
        "tags": fact.tags,
        "formats": ["short", "post", "carousel", "text"],
        "status": "draft",
        "fact_ids": [fact.id],
    }
    if fact.data.get("question"):
        item["question"] = fact.data["question"]
    return item


def verify_urls(sources: dict[str, dict], only_unverified: bool = True, timeout: int = 20) -> dict[str, str]:
    """Fetch each source URL; return {id: 'ok' | 'HTTP 404' | 'error: ...'}. Needs internet."""
    import requests

    results = {}
    headers = {"User-Agent": "Mozilla/5.0 (compatible; fact-link-check)"}
    for sid, s in sources.items():
        url = s.get("url")
        if not url or (only_unverified and s.get("verified_on")):
            continue
        try:
            r = requests.get(url, headers=headers, timeout=timeout, allow_redirects=True, stream=True)
            results[sid] = "ok" if r.status_code < 400 else f"HTTP {r.status_code}"
            r.close()
        except requests.RequestException as exc:
            results[sid] = f"error: {type(exc).__name__}"
    return results


# ---------------------------------------------------------------- keeping the bank fresh
HASH_FILE = config.ROOT / "data" / "source_hashes.json"
INBOX = FACTS_DIR / "_inbox"
UA = {"User-Agent": "Mozilla/5.0 (compatible; fact-bank-refresh)"}


def page_text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", text).strip()


def fetch_page(url: str, timeout: int = 30) -> str:
    import requests

    r = requests.get(url, headers=UA, timeout=timeout)
    r.raise_for_status()
    return page_text(r.text)


def refresh(sources: dict[str, dict], fetch=fetch_page, hashes: dict | None = None) -> dict:
    """Visit every source with a link. Returns {'texts','changed','new','failed','hashes'}.

    A source is 'changed' when its page text differs from the last run; that is the cue
    to look for new facts. `fetch` is injectable so tests need no network.
    """
    import hashlib

    hashes = dict(hashes if hashes is not None else _load_hashes())
    out = {"texts": {}, "changed": [], "new": [], "failed": {}, "hashes": hashes}
    for sid, s in sources.items():
        if not s.get("url"):
            continue
        try:
            text = fetch(s["url"])
        except Exception as exc:  # network errors, 4xx/5xx
            out["failed"][sid] = f"{type(exc).__name__}: {exc}"[:200]
            continue
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        out["texts"][sid] = text
        if sid not in hashes:
            out["new"].append(sid)
        elif hashes[sid] != digest:
            out["changed"].append(sid)
        hashes[sid] = digest
    return out


def _load_hashes() -> dict:
    import json

    return json.loads(HASH_FILE.read_text(encoding="utf-8")) if HASH_FILE.exists() else {}


def save_hashes(hashes: dict) -> None:
    import json

    HASH_FILE.parent.mkdir(parents=True, exist_ok=True)
    HASH_FILE.write_text(json.dumps(hashes, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip().lower()


def propose(source_id: str, source: dict, text: str, known: list[str], ask=None) -> list[dict]:
    """Ask Claude for NEW facts found on a source page. Needs ANTHROPIC_API_KEY.

    Safety rule: a candidate is kept only if its `evidence_quote` appears verbatim in the
    fetched page text, so nothing the model invents can reach the inbox.
    """
    import json
    import os

    prompt = (
        "You extract facts for a family-friendly educational channel. From the PAGE TEXT below, list up to 5 "
        "interesting facts NOT already covered by KNOWN CLAIMS. Use only what the page states. Reply with JSON only: "
        '[{"claim": <=90 chars, "details": [1-3 lines, each <=170 chars], "evidence_quote": exact sentence copied from the page}].\n\n'
        f"KNOWN CLAIMS: {json.dumps(known)[:3000]}\n\nPAGE TEXT:\n{text[:12000]}"
    )
    if ask is None:
        import requests

        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            return []

        def ask(p: str) -> str:
            r = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={"model": os.environ.get("FACTS_MODEL", "claude-sonnet-5-5"), "max_tokens": 1500,
                      "messages": [{"role": "user", "content": p}]},
                timeout=90,
            )
            r.raise_for_status()
            return r.json()["content"][0]["text"]

    try:
        raw = ask(prompt)
        cands = json.loads(raw[raw.index("[") : raw.rindex("]") + 1])
    except (ValueError, KeyError, IndexError):
        return []
    page = _norm(text)
    keep = []
    for c in cands:
        quote = _norm(str(c.get("evidence_quote", "")))
        if not c.get("claim") or len(quote) < 20 or quote not in page:
            continue
        keep.append({"claim": c["claim"][:MAX_HOOK], "details": [d[:MAX_POINT] for d in c.get("details", [])][:3],
                     "evidence_quote": c["evidence_quote"], "from_source": source_id, "source_url": source.get("url"),
                     "status": "needs_review"})
    return keep


def write_inbox(candidates: list[dict], day: str) -> Path | None:
    import yaml as _yaml

    if not candidates:
        return None
    INBOX.mkdir(parents=True, exist_ok=True)
    path = INBOX / f"{day}.yaml"
    path.write_text(_yaml.safe_dump({"candidates": candidates}, sort_keys=False, allow_unicode=True, width=140), encoding="utf-8")
    return path


# ---------------------------------------------------------------- importing researched facts
def slug(text: str, max_len: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:max_len].strip("-")


def import_research(doc: dict, facts: list[Fact] | None = None, sources: dict[str, dict] | None = None,
                    day: str = "") -> tuple[dict[str, list[dict]], dict[str, dict], list[str]]:
    """Turn a researched-facts document (see docs/RESEARCH.md) into bank entries.

    Returns (new_facts_by_file, new_sources, problems). Nothing is written here. Imported facts are
    marked `review: unreviewed`; they only become posts through `facts draft`, and drafts still need
    the owner's approval. Existing sources are reused; a clash on id with a different link is an error.
    """
    facts = facts if facts is not None else load_facts()
    sources = dict(sources if sources is not None else load_sources())
    topics = config.brand()["topics"]
    problems: list[str] = []
    topic = doc.get("topic")
    subtopic = str(doc.get("subtopic") or "").strip()
    if topic not in topics:
        problems.append(f"topic '{topic}' is not one of {sorted(topics)}")
    if not subtopic:
        problems.append("missing 'subtopic'")
    new_sources: dict[str, dict] = {}
    for s in doc.get("sources") or []:
        name = str(s.get("name") or "").strip()
        url = s.get("url")
        sid = s.get("id") or slug(name)
        if not name or not sid:
            problems.append(f"source needs a name: {s}")
            continue
        if not url:
            problems.append(f"source '{sid}': a link (url) is required for researched facts")
        entry = {"name": name, "url": url, "type": s.get("type", "other")}
        if sid in sources:
            if sources[sid].get("url") != url:
                problems.append(f"source id '{sid}' already exists with a different link; pick another id")
            continue
        sources[sid] = entry
        new_sources[sid] = entry
    known_claims = {_norm(f.claim) for f in facts}
    known_ids = {f.id for f in facts}
    out: list[dict] = []
    for i, raw in enumerate(doc.get("facts") or [], 1):
        claim = str(raw.get("claim") or "").strip()
        label = f"fact #{i} ({claim[:30]})"
        if not claim:
            problems.append(f"fact #{i}: missing claim")
            continue
        if _norm(claim) in known_claims:
            problems.append(f"{label}: already in the bank (duplicate claim)")
            continue
        known_claims.add(_norm(claim))
        fid = raw.get("id") or f"{topic}-{slug(claim)}"
        if fid in known_ids:
            problems.append(f"{label}: id '{fid}' already exists")
            continue
        known_ids.add(fid)
        if not raw.get("sources"):
            problems.append(f"{label}: needs at least one source id")
        entry = {"id": fid, "claim": claim, "details": [str(d).strip() for d in raw.get("details") or []],
                 "sources": list(raw.get("sources") or []), "tags": list(raw.get("tags") or []),
                 "review": "unreviewed", "origin": "claude-research"}
        if day:
            entry["imported_on"] = day
        for key in ("hook", "question", "evidence_quote"):
            if raw.get(key):
                entry[key] = str(raw[key]).strip()
        if entry.get("hook") and len(entry["hook"]) > MAX_HOOK:
            problems.append(f"{label}: hook is over {MAX_HOOK} characters")
        if len(claim) > MAX_HOOK and not entry.get("hook"):
            problems.append(f"{label}: claim is over {MAX_HOOK} characters; shorten it or add a 'hook'")
        out.append(entry)
    if not out and not problems:
        problems.append("no facts found in the file")
    if not problems:
        trial = [Fact(data=e, topic=topic, subtopic=subtopic,
                      path=FACTS_DIR / str(topic) / f"{slug(subtopic)}.yaml") for e in out]
        problems += validate(trial, sources)
    return {f"{topic}/{slug(subtopic)}.yaml": out}, new_sources, problems


def write_import(doc: dict, by_file: dict[str, list[dict]], new_sources: dict[str, dict]) -> list[Path]:
    """Append imported facts to their subtopic files and register new sources."""
    written = []
    for rel, entries in by_file.items():
        path = FACTS_DIR / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        existing = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None
        existing = existing or {"topic": doc["topic"], "subtopic": doc["subtopic"], "facts": []}
        existing.setdefault("facts", []).extend(entries)
        path.write_text(yaml.safe_dump(existing, sort_keys=False, allow_unicode=True, width=140), encoding="utf-8")
        written.append(path)
    if new_sources:
        allsrc = load_sources() | new_sources
        SOURCES_FILE.write_text(yaml.safe_dump(allsrc, sort_keys=False, allow_unicode=True, width=140), encoding="utf-8")
    return written
