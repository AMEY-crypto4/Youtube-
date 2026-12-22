# Monetisation checklist (YouTube Partner Program)

Notes from Dec 2025. Check YouTube's Help Center for the current wording before relying on any of this.

- **Inauthentic / mass-produced content.** Since 15 July 2025 YouTube's Partner Program policy targets mass-produced, repetitive content (for example near-identical slideshow videos with a synthetic voice). Reporting says AI use is not banned, but content with no original commentary or value can be ineligible.
  - Keep videos genuinely different: vary hooks, structure, visuals and topics; add real commentary, a clear point and a source on every item.
  - Do not upload many videos a day from one template; start with one per day and review the first ones by hand.
  - Add your own voice, footage or on-camera segments over time. A fully templated channel is the main risk.
- **Voice.** `edge-tts` calls Microsoft Edge's unofficial read-aloud service. Microsoft has not licensed that for commercial use, so treat it as **preview only**. For a monetised channel use `TTS_BACKEND=azure` (official Azure AI Speech, free tier of 500k characters a month, same voice names) with secrets `AZURE_SPEECH_KEY` and `AZURE_SPEECH_REGION`.
- **Fonts.** Fredoka and Nunito are SIL Open Font License: free for commercial use, licences in `brand/fonts/`.
- **Images and logo.** Only the brand kit art and generated gradients are used. No stock photos, music or third-party clips are included. If you add music, use YouTube Audio Library or a licence that allows monetisation.
- **Facts.** Every item cites a source; the owner fact-checks before approving.
