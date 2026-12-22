# Brand kit

Everything visual comes from `brand/brand.yaml`. Change a value there and every future image and video updates. See `brand/preview.png` for the live overview.

## Identity

| | |
|---|---|
| Name / handle | **Mind Snacks** / `@MindSnacks` (backup `@MindSnacksDaily`) (set in `brand.name`, `brand.handle`) |
| Logo | `brand/logo.png` if present (square, transparent PNG); otherwise a monogram circle from `brand.short_name` |
| Tagline | "Snack smart. Daily." |
| Fonts | Fredoka Bold / SemiBold (headlines, points, video lines), Nunito Regular (body, notes). SIL Open Font License, bundled in `brand/fonts/`. Palette: snack yellow `#FFD23F`, midnight ink `#1B1437`, bite coral `#FF5A36`, fresh mint `#3DDC97`. Channel art, watermark and thumbnail templates are in `brand/kit/` |

## One layout, five colour worlds

The **layout never changes**: logo and name top-left, topic chip, headline, body, footer with handle and "Follow • Save • Share". Only the colours change by topic, so the feed has variety while staying instantly recognizable.

| Topic | Chip label | Accent |
|---|---|---|
| Facts | Facts | cyan `#4CC9F0` |
| Psychology | Psychology | pink `#F72585` |
| AI & Productivity | AI & Productivity | teal `#2DD4BF` |
| Money Habits | Money Habits | lime `#A3E635` |
| Stoic Wisdom | Stoic Wisdom | orange `#FB923C` |

The master accent `#FFD23F` (snack yellow) is reserved for the logo, handle and footer rule on every asset.

## Voice and writing rules

- **One idea per post.** If it needs two ideas, make two items.
- **The hook must stand alone** as a headline (max 90 characters). No "In this video".
- **Short, concrete sentences.** Numbers, names and dates beat adjectives.
- **Be accurate before being catchy.** Every factual item cites a source. Say "about", "median" or "assumed" when it is true.
- **End with the lesson or a question**, never a cliffhanger you do not pay off.
- Plain, warm tone. No hype words (mind-blowing, insane, you won't believe).

## Hard rules

- **Money:** educational only. Never recommend a specific stock, coin or product, and never promise returns. The disclaimer is added automatically.
- **Psychology and health:** describe research, never diagnose or advise treatment.
- **Quotes:** only use a quote if you can cite where it appears. When unsure, paraphrase and say so ("Seneca wrote that...").
- **No copied text** from articles, videos or other channels. Write in your own words.
- **No fake urgency, no engagement bait** ("like or something bad happens").

## Changing the brand safely

1. Edit `brand/brand.yaml` (or replace `brand/logo.png`).
2. `python -m autopilot validate` then `python -m autopilot brand-sheet`.
3. Look at `brand/preview.png` and commit both.

Adding a topic: add it under `topics:` in `brand.yaml` (accent, two gradient colours, hashtags, disclaimer), add a weekday slot in `config/schedule.yaml`, and create `content/library/<topic>/`.
