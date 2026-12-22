# Mind Snacks go-live plan (zero cost)

Everything here is free. Nothing is uploaded until you approve items and switch on publishing.

## How the pieces fit
1. **Content library** (`content/library/`): ~90 sourced drafts. You fact-check, then approve.
2. **Renders** (`python -m autopilot export <folder>`): a 9:16 video and a 4:5 image for each item, local female voice (Kokoro, Apache 2.0, free for commercial use), subtle `@MindSnacks` watermark.
3. **Content manager** (`python -m autopilot manage serve`, from PR 15): review, playlists, a 90-day calendar and an upload manifest.
4. **Posting**: either the daily GitHub Action (`run-daily`: YouTube, then Facebook and Instagram Reels), or bulk upload by hand using the manager's manifest.

## Merge order (CI green and your OK first)
1. **PR 13** (research flow): independent, CI already green.
2. **PR 16** (rebrand, Meta posting, watermark, voice, export): after 13. Touches `autopilot/cli.py`, so GitHub may ask for a small rebase.
3. **PR 15** (content manager): last. I trial-merged 13, 15 and 16 together: no conflicts, 72 tests pass, `validate` clean.
The red pip-audit check on Pillow affects all three; it is unrelated and has no fix release yet (the manager thread is raising it).

## Steps only you can do, in order
1. **YouTube channel.** When the name cooldown ends, create the channel "Mind Snacks". Branding: picture, banner and description from `brand/kit/`. (Watermark: the supplied watermark file was damaged, so the in-video handle mark replaces it.)
2. **Facebook Page + Instagram Professional account**, linked together (follow `docs/META_SETUP.md`). Free.
3. **Review**: open the manager, watch a sample from each topic, fact-check the sources, approve what you like. Only you approve.
4. **YouTube upload route, pick one:**
   - *Manual bulk (no setup):* YouTube Studio lets you upload many videos at once and schedule each. Use the manager's manifest for titles, descriptions and dates. Instagram and Facebook can schedule Reels from Meta Business Suite for free.
   - *Automatic (daily Action):* create a Google Cloud project, enable YouTube Data API v3, make an OAuth client, get a refresh token, and add GitHub secrets `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` (see `docs/OPERATIONS.md`). Uploads from a new API project are forced **private** until Google audits the project, so expect to flip them public yourself at first.
5. **Meta secrets** (only for automatic posting): `META_PAGE_ID`, `META_PAGE_TOKEN`, `IG_USER_ID`.
6. **Dry run**: Actions > Daily publish > Run workflow (dry run is the default), then `python -m autopilot doctor`.
7. **Go live**: set repository variable `AUTOPUBLISH=true`. Start with `YT_PRIVACY=private` or `unlisted`, check the first posts, then switch to `public`. `PUBLISH_KILL=1` stops everything instantly.

## What stays free, and the limits
| Part | Cost | Limit to know |
|---|---|---|
| GitHub repo + Actions | free | Public repo: unlimited minutes. Private repo: 2,000 min/month, plenty for one run a day |
| Voice (Kokoro, local) | free | ~350 MB model, cached in CI; sounds good but not human. Optional upgrade: Azure Speech free tier (`TTS_BACKEND=azure`) |
| Fonts, logo | free | Fredoka and Nunito are SIL OFL |
| YouTube API | free | Default quota allows about 5 to 6 uploads a day: fine for 1 a day |
| Meta Graph API | free | Instagram: about 25 API-published posts per day; fine |
| Music | none used | Add only YouTube Audio Library tracks |

## Monetisation reality check
Needs YouTube Partner Program eligibility (1,000 subscribers plus 4,000 watch hours or 10 million Shorts views in 90 days, per YouTube's published rules: check the current numbers). See `docs/MONETISATION.md`: keep videos varied, add real commentary over time, one upload a day to start.

## Daily routine once live
Nothing on most days. Weekly: check the Action runs and `status` runway, approve more drafts, look at the manager's insights tab and ask Claude for more of what performs.

## Video formats and rollout order
- Five formats, planned per topic in `brand/brand.yaml` (`style_plan`): **tf** (True-or-false quiz, 3-2-1 countdown, mint TRUE reveal), **number** (giant hero number opens), **list** (numbered snacks, faster pace), **quote** (dark quote card, slower pace), **standard**. Override one item with `style:` in its YAML. Voice speed, motion (push-in or pull-out) and layout differ by format. The image posts still use one layout.
- `manifest.json` has a `rank` per item (1 = post first) and its `style`. Rank is a judgement, not data: broad-appeal curiosity topics (animals, space, body, history, tech) score highest, then psychology, then money, Stoic quotes and AI tips; items with a hard number and a short hook get a bonus; the order then avoids repeating a topic or format back to back. Re-rank from real view stats once you have them (manager Insights).
