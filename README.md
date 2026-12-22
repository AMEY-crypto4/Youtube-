# Content Autopilot

A free, automated pipeline that turns a library of written lessons into **branded videos, image posts, carousels and written posts**, and publishes a new one every day from GitHub Actions. No laptop needed.

```
content/library/*.yaml  ->  review & approve  ->  daily render  ->  publish  ->  state saved to git
   (you / Claude write)       (you, 5 min)      (voice+ffmpeg)    (YouTube)     (log + status)
```

**Topics:** Facts (space, science, human body, animals, history, geography), Psychology, AI & Productivity, Money Habits, Stoic Wisdom.

| Doc | What it covers |
|---|---|
| [docs/OPERATIONS.md](docs/OPERATIONS.md) | How content is managed day to day, go-live checklist, troubleshooting |
| [brand/BRAND.md](brand/BRAND.md) | The brand kit: colours, fonts, voice, rules |
| `brand/preview.png` | One-image overview of the brand (regenerate: `python -m autopilot brand-sheet`) |

## Quick start (any machine, or a Claude Code cloud session)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m autopilot validate     # brand kit + every content item
.venv/bin/python -m autopilot status       # how much content is ready
.venv/bin/python -m autopilot plan         # what publishes over the next 14 days
.venv/bin/python -m autopilot render facts-space-001   # render one item into out/
```

Needs Python 3.12+ and ffmpeg. Voiceover uses the free `edge-tts` service.

## Commands

| Command | Purpose |
|---|---|
| `validate` | Check the brand kit and every content item (also runs on every PR) |
| `status [--fail-below]` | Approved / draft / published counts and days of runway per topic |
| `plan [--days N]` | Preview what publishes on the next N days |
| `approve <ids...>` / `approve --all` | Release reviewed drafts to the queue |
| `approve --retry-failed` | Put failed items back in the queue |
| `render <id> [--formats short post carousel text]` | Render one item to `out/` without publishing |
| `studio import <file.csv\|json> [--dry-run]` | Bulk-create drafts (status always `draft`, all-or-nothing validation) |
| `studio export <out.csv\|json>` | Dump selected items for spreadsheet editing |
| `studio edit [selectors] --add-tag/--remove-tag/--add-source/--set-formats/--set field=value/--find --replace [--dry-run]` | Bulk edit drafts; never changes status, id or topic |
| `studio render [selectors] [--formats ..]` | Bulk re-render into `out/` (default silent backend) |
| `studio preview [selectors]` | Contact sheet of post images at `out/studio/index.html` |
| `brand-sheet` | Regenerate `brand/preview.png` |
| `run-daily [--dry-run] [--force]` | What the scheduled workflow runs |

Studio selectors: `--ids`, `--topic`, `--status`, `--tag`, `--match` (hook substring). CSV lists use `|` as separator; points come from `point1..point5` or a `points` column.

## What each item produces

| Format | Output |
|---|---|
| `short` | 1080x1920 voiceover video for YouTube Shorts, Instagram Reels, Facebook Reels |
| `post` | 1080x1350 branded image post |
| `carousel` | Cover + one slide per point + closing slide |
| `text` | Written posts sized for Threads (500 chars), Facebook, Instagram captions, WhatsApp Channel, YouTube Community, each ending with a discussion question |

## Status of each platform

| Platform | Status |
|---|---|
| YouTube (video upload) | Automated (needs one-time OAuth setup, see OPERATIONS) |
| Instagram Reels, Facebook Reels | Posted automatically after YouTube when the Meta secrets are set (see `docs/META_SETUP.md`); skipped otherwise |
| Threads | Assets and captions generated and attached to every run; automatic posting planned |
| WhatsApp Channel | No public posting API exists. Ready-to-send text and image are in each run's `outbox` artifact |
| YouTube Community posts | YouTube offers no API for these. Ready-to-paste text is in the `outbox` artifact |
