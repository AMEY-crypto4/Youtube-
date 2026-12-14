# Project guide for Claude

Automated content pipeline: YAML content library -> branded renders (ffmpeg, Pillow, edge-tts) -> YouTube upload via GitHub Actions. Read `README.md` and `docs/OPERATIONS.md` first.

## Conventions
- Run from the repo root: `python -m autopilot <command>`. Use the `.venv`.
- **All styling comes from `brand/brand.yaml`.** Never hard-code colours, fonts, handles or CTAs in code.
- Content files: `content/library/<topic>/<id>.yaml`, filename == id, folder == topic. New items are always `status: draft`. **Never set `approved` yourself; only the owner approves after fact-checking.**
- Every factual claim needs a real source you are confident exists. If unsure of a fact or a quote, leave it out. Do not invent URLs.
- Money items: educational only, no recommendations or return promises.
- Run `python -m autopilot validate` and `python -m pytest -q` before committing. CI runs both.
- Never commit secrets. YouTube/Meta tokens live only in GitHub Actions secrets.

## Cloud-session network notes
- The environment allows only `speech.platform.bing.com` beyond defaults. edge-tts needs its proxy passed explicitly in the sandbox (handled in `autopilot/tts.py` via `HTTPS_PROXY`); it is flaky, so calls retry with backoff.
- Use `--backend silent` for renders when you only need layout checks.

## Writing a batch of content
1. `python -m autopilot status` to find the thinnest topics.
2. Create drafts matching `content/schema.json` (hook <= 90 chars, 1-5 points, sources, a discussion `question`).
3. Open a PR; the owner reviews, merges and approves.
