# Operations guide

How content is created, reviewed, published and monitored. The system is designed so your daily job is a **two-minute check**, and your weekly job is **reviewing one batch of drafts**.

## 1. The content lifecycle

```
draft  ->  approved  ->  published
              \->  failed  -> (approve --retry-failed) -> approved
```

| Status | Meaning | Who changes it |
|---|---|---|
| `draft` | Written, not yet reviewed. Never publishes. | Writer (you or Claude) |
| `approved` | Reviewed and fact-checked. Eligible to publish. | You, via `approve` |
| `published` | Went out. `published_on` and `youtube_video_id` are recorded. | The daily job |
| `failed` | The daily job hit an error; the reason is in `notes`. | The daily job |

**Nothing publishes without your approval.** That one gate protects you from factual errors and from YouTube's "mass-produced content" policy.

## 2. Where everything lives

| Thing | Location |
|---|---|
| One post = one YAML file | `content/library/<topic>/<id>.yaml` |
| Field rules | `content/schema.json` |
| Look and feel | `brand/brand.yaml` |
| Which topic runs on which weekday | `config/schedule.yaml` |
| History of every publish attempt | `data/published.jsonl` |
| Rendered assets from the last runs | GitHub Actions artifact named `outbox` (kept 14 days) |

An item looks like this:

```yaml
id: facts-space-001          # topic-subtopic-number, must match the filename
topic: facts                 # one of the keys in brand/brand.yaml
subtopic: Space              # shown on the chip
hook: "A day on Venus is longer than its year."     # max 90 chars, must work as a headline
points:                      # 1-5 lines; each is on-screen text AND spoken
  - "Venus spins so slowly that one full rotation takes about 243 Earth days."
sources: ["NASA Science: Venus facts"]   # required for facts, psychology, money, stoic wisdom
question: "Which planet's day or year surprises you most?"   # closes written posts
formats: [short, post, carousel, text]
status: draft
```

## 3. The weekly routine (about 20 minutes)

1. Run `python -m autopilot status`. It shows approved content and days of runway per topic.
2. Ask Claude (in a session on this repo) for a batch of new items for the thinnest topics. Claude writes `draft` files and opens a pull request.
3. **Review the PR.** For every factual claim, open the source and confirm it. Reject or edit anything you cannot verify.
4. Merge, then run `python -m autopilot approve <ids>` (or `--all` for a batch you have fully reviewed) and commit.
5. Run `python -m autopilot plan` to preview the next 14 days.

Aim for **14+ days of runway** at all times. When it drops below 7 days the daily job opens a GitHub issue called "Content runway low".

## 4. What happens every day

The `Daily publish` workflow (`.github/workflows/daily.yml`):

1. Validates the brand kit and every content item.
2. Picks the oldest approved item for today's topic. If that topic is empty it takes any approved item, so a gap never means a missed day.
3. Renders the video, image post, carousel and written posts.
4. Uploads the Short to YouTube (only when `AUTOPUBLISH` is `true`).
5. Marks the item `published`, appends to `data/published.jsonl`, and commits that back to the repo.
6. Saves every asset as an `outbox` artifact, so you can also post to WhatsApp, Instagram or Threads by hand from your phone.
7. On failure, marks the item `failed` and opens a GitHub issue with a link to the run.

**Your daily check:** the Actions tab shows a green tick, or you get a GitHub issue / email. That is all.

## 5. Go-live checklist

Until `AUTOPUBLISH` is `true`, the **scheduled** run does not start at all (no failure emails while you are still setting up). Manual runs always work.

Do these once, in order. Steps 1-3 and 6 are done at github.com in a phone browser if needed.

- [ ] **Brand:** edit `brand/brand.yaml`: `brand.name`, `brand.handle`. Optionally add `brand/logo.png` (square, transparent). Run `python -m autopilot brand-sheet` and look at `brand/preview.png`.
- [ ] **YouTube credentials:** follow section 6, then add three repo **secrets**: `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`.
- [ ] **Review and approve** at least 14 days of content (section 3).
- [ ] **Dry run:** Actions > Daily publish > Run workflow, leave "dry run" ticked. Download the `outbox` artifact and check the video and posts.
- [ ] **Private test:** add repo **variable** `AUTOPUBLISH` = `true` (keep `YT_PRIVACY` unset, so uploads stay private). Run the workflow once with dry run unticked and confirm the video appears privately in YouTube Studio.
- [ ] **Audit:** submit YouTube's API compliance audit. Until it passes, API uploads are forced private.
- [ ] **Go public:** set repo variable `YT_PRIVACY` = `public` once the audit passes.
- [ ] Optionally set `PUBLISH_TZ` (for example `Asia/Kolkata`) so weekdays follow your timezone, and change the cron time in `daily.yml`.

## 6. YouTube OAuth setup (one time)

1. console.cloud.google.com: create a project and enable **YouTube Data API v3**.
2. **OAuth consent screen:** External, add your email as a test user, add scope `youtube.upload`, then **publish the app to "In production"**. Apps left in "Testing" issue refresh tokens that expire after 7 days and the daily job will silently stop.
3. **Credentials:** create an OAuth client of type **Web application** with authorized redirect URI `https://developers.google.com/oauthplayground`.
4. Open the Google OAuth Playground > gear icon > tick "Use your own OAuth credentials", enter the client ID and secret, authorize `https://www.googleapis.com/auth/youtube.upload` signed in as the channel owner (choose the right channel if it is a Brand Account), exchange the code, and copy the **refresh token**.
5. Add the three values as repo secrets. **Never paste them into chat, issues or commits.** If one leaks, revoke it at myaccount.google.com/permissions and generate a new one.

Quota: the default 10,000 units a day allows about 6 uploads (1,600 units each).

## 7. Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Issue "Daily publish failed" | Open the linked run. The item is `failed` with the reason in `notes`. Fix the cause, then `python -m autopilot approve --retry-failed`. |
| "voice synthesis failed" | The free `edge-tts` service refused or was unreachable (it can rate-limit cloud IPs). Re-run the workflow later. If it keeps happening, switch voice via the `TTS_VOICE` variable, or tell Claude to add a fallback voice engine. |
| YouTube upload fails with 401 | The refresh token was revoked or expired. Check the consent screen is "In production", then generate a new token. |
| Upload works but the video is private | Expected until the API audit passes, or `YT_PRIVACY` is not `public`. |
| Nothing published today | Either `AUTOPUBLISH` is not `true` (dry run), or no approved content. Run `status`. |
| "NO APPROVED CONTENT AVAILABLE" | Runway hit zero. Approve more drafts. |
| Validation errors on a PR | Run `python -m autopilot validate`; messages name the file and field. |

## 8. Safety rules built in

- Items never publish without `approved`.
- `AUTOPUBLISH` must be explicitly `true` for anything to go live; manual runs default to dry run.
- One publish per day: a second run the same day does nothing unless forced.
- Money content always carries the "Educational content only, not financial advice" line.
- Facts, psychology, money and stoic items must cite a source.
- Secrets only ever live in GitHub Actions secrets.

## 8. Safety and reliability controls

| Control | How it works |
|---|---|
| **Dry run by default** | Uploads happen only when `AUTOPUBLISH` is exactly `true` **and** the run is not `--dry-run` **and** no kill switch is active. |
| **Kill switch** | Commit an empty `config/KILL_SWITCH` file, or set repo variable `PUBLISH_KILL=1`. Runs keep rendering but never upload. Remove it to resume. |
| **No double posts** | One-per-day check, a per-item check against `data/published.jsonl`, and an in-flight marker (`data/inflight.json`) written before every upload. If an upload dies with an unknown outcome, the marker blocks all further live runs and the daily job opens an issue. Check the channel, then `python -m autopilot clear-inflight`. |
| **Retries** | Upload resumes the same YouTube session with exponential backoff and jitter on 5xx/429/network errors; 4xx errors fail fast. Voice synthesis retries with backoff and caches results. |
| **Secrets** | Only in GitHub secrets, exposed to the publish step alone. Errors, item notes, the publish log and logs are scrubbed of token shapes and secret values before being written. A test fails if anything credential-shaped is committed. |
| **Input checks** | Bad YAML, bad `--date`, bad `YT_PRIVACY`, bad `PUBLISH_TZ`, over-long or `<>` titles, oversize/over-long video are rejected with a clear message. Item and log writes are atomic. |
| **Health** | `python -m autopilot doctor` runs before every daily publish and weekly (`health.yml`, also runs `pip-audit`). |
| **Dependencies** | `requirements.lock` pins every package; CI installs with it and runs `pip-audit`. Dependabot proposes updates weekly. Regenerate the lock with `pip freeze > requirements.lock` in a clean venv. |

## Content manager (no command line needed)

Double-click `Start Content Manager.command` (Mac) or `Start Content Manager.bat` (Windows). A page opens with:
**Library** (every post, filter by topic/status/playlist), **Review** (tick drafts and approve them), **Playlists**,
**Calendar** (90 days, one video and one image post per day, swap any day), **Upload** (bulk upload plan and CSV manifest),
**Insights** (topic ranking from view counts) and **Settings** (post time, time zone). Nothing is uploaded from it.

- Command line equivalents: `python -m autopilot manage serve | plan | manifest | insights | import-stats FILE | export-html | apply FILE`.
- `manage export-html` makes a read-only copy; decisions made there download as `my-changes.json`, applied with `manage apply my-changes.json`.
- Playlists: `config/playlists.yaml`. Pins and settings: `data/pins.yaml`, `config/manager.yaml`. View counts: `data/analytics.csv`.
- Default post time is 21:00 India time (15:30 UTC) for a worldwide audience; change it in Settings.
- YouTube's free API quota allows only a few uploads a day, so a bulk upload is planned as daily batches (Upload tab) with each video scheduled for its future date.
