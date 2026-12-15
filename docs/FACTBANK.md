# Fact bank

A store of sourced facts per topic and subtopic. Posts are generated *from* facts, so every post inherits real sources.

```
content/facts/sources.yaml                 every source once: name, link, type, verified_on
content/facts/<topic>/<subtopic>.yaml      facts: id, claim (the hook), details (the points), source ids, tags
content/facts/_inbox/<date>.yaml           unreviewed candidates found by the updater (not part of the bank)
data/source_hashes.json                    page fingerprints, used to spot changed sources
```

## Commands
| Command | What it does |
|---|---|
| `facts stats [--warnings]` | counts per topic, link coverage, facts not yet used in a post |
| `facts list [--topic T]` | list fact ids and claims |
| `facts draft [ids] [--topic T] [--limit N]` | turn unused facts into `status: draft` posts (never approved) |
| `facts verify [--write]` | check that each source link loads |
| `facts import FILE [--dry-run] [--draft]` | add facts you researched with Claude (validated, marked unreviewed). See `docs/RESEARCH.md` |
| `facts update [--propose]` | the refresh: visit every source, flag changed pages, record link status; with `--propose` ask Claude for new candidates |

## Researching with Claude (free)
See [RESEARCH.md](RESEARCH.md): paste the reusable prompt into Claude, then `facts import` the YAML it returns. No API key needed.

## The update button
GitHub: **Actions > Update fact bank > Run workflow**. It also runs weekly. It opens a **draft pull request** with link results and any candidates in `_inbox/`. Add the repo secret `ANTHROPIC_API_KEY` to enable `--propose`; without it the run still checks links and detects changed pages.

Safety rules:
- A candidate is kept only if its `evidence_quote` appears word for word in the fetched page, so invented facts are dropped.
- Candidates never enter the bank or the library by themselves. You review the PR, move good ones into a subtopic file, then `facts draft`, then `approve`.
- Sources that block bots or sit behind logins show as UNREACHABLE; the PR lists them.

## Rules for adding facts
- Every fact needs a real source you are confident exists. Prefer official bodies, journals, established encyclopedias and primary texts; aim for two or more per fact (`facts stats --warnings`).
- Use `url: null` rather than guessing a link. Links are only trusted once `verified_on` is set.
- Money facts stay educational: no recommendations or return promises.
