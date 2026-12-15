# Research flow (no API key needed)

Curio Daily's facts are researched by you with Claude, then imported. Nothing is paid for beyond the Claude you already use, and nothing publishes without your approval.

```
you ask Claude to research a topic -> Claude returns a research YAML
-> facts import (validates, adds unreviewed facts + sources) -> facts draft -> pull request -> you approve
```

## Steps
1. Open Claude (this project or claude.ai, with web search on) and paste the prompt below, filling in the topic.
2. Save Claude's YAML as a file (e.g. `research/space.yaml`), or pipe it in with `-`. Ask Claude in this project to do the import and open the pull request for you if you prefer.
3. Check it: `python -m autopilot facts import research/space.yaml --dry-run`
4. Import and make drafts: `python -m autopilot facts import research/space.yaml --draft`
5. Check links: `python -m autopilot facts verify --write`, then `python -m autopilot validate`.
6. Open a PR. Read the facts against their sources, then approve (`python -m autopilot approve <ids>`) only what you trust.

Imported facts carry `review: unreviewed` and `origin: claude-research`. Drafts made from them are always `status: draft`. Duplicates (same claim or id) and bad sources are rejected before anything is written.

The optional automatic path (`facts update --propose`, needs `ANTHROPIC_API_KEY`) still works and is unchanged; you do not need it.

## Reusable prompt
Copy everything in the block, replacing the bracketed parts.

```
You are researching facts for "Curio Daily", a family-friendly educational channel (short videos and posts).

Topic: [topic: facts | psychology | ai-tools | money | motivation]
Subtopic: [e.g. Space, up to 24 characters]
Angle or questions I care about: [optional]
How many facts: [e.g. 10]

Rules:
- Use web search. Open the actual pages. Use only pages you really read.
- Prefer official bodies, journals, established encyclopedias, primary texts. Aim for 2+ sources per fact.
- Every fact is one surprising, checkable claim of 90 characters or fewer, with 1-5 plain-language detail lines (8-170 characters each).
- Only include a fact if its source clearly states it. If you are unsure of a number, date or quote, leave the fact out. Never invent a URL.
- Copy one exact sentence from the source into evidence_quote.
- Family friendly. Money topics: educational only, no recommendations or return promises. No health claims beyond what the source states.
- Skip anything already in my bank: [paste output of `python -m autopilot facts list --topic X`, optional].

Reply with ONLY one YAML document in exactly this shape:

topic: ...
subtopic: ...
sources:
  - id: short-kebab-id
    name: 'Publisher: page title'
    url: https://...
    type: official | encyclopedia | journal | primary | book | other
facts:
  - claim: ...
    details: [..., ...]
    sources: [short-kebab-id, ...]
    tags: [..., ...]
    question: a discussion question (optional)
    evidence_quote: exact sentence from the source (optional)
```

A filled-in blank template is in [research-template.yaml](research-template.yaml).
