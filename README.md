# Urdu Story Video Factory

Creates a vertical Urdu storytelling video for YouTube Shorts and Instagram Reels.

## Features
- Pakistani Urdu narration and captions in Urdu script; no Devanagari/Hindi voice fallback.
- Mixed evergreen topics: science, space, history, Islamic history, mysteries, nature and surprising facts.
- A different visual for each scene with slow cinematic zoom.
- Pexels photos if `PEXELS_API_KEY` is configured; otherwise Wikimedia Commons files with detected reusable-license labels; otherwise generated branded artwork.
- MP4, MP3, SRT, story JSON and publishing notes are uploaded as a GitHub Actions artifact.
- Scheduled daily run plus manual run.

## GitHub Secrets
Required: `GROQ_API_KEY`
Optional: `PEXELS_API_KEY` (workflow works without it).

Never put API keys directly in `config.json` or source code.

## Run
1. Open repository Settings → Secrets and variables → Actions.
2. Add `GROQ_API_KEY` as a repository secret.
3. Optionally add `PEXELS_API_KEY`.
4. Open Actions → Build Daily Urdu Story Short → Run workflow.
5. Download artifact `urdu-story-short-N`.

## Notes
- Review claims before publishing; this is not automatic fact-checking.
- Check individual Commons image license terms and attribution before publishing.
- No Pinterest API or Pinterest scraping is used.
- Edge TTS is an online service. Retries and Urdu voice failover are enabled, but temporary service outages can still fail a run.
- Caption timing is approximate; review the result before publishing.

## Images
Add the `PIXABAY_API_KEY` secret (free key: https://pixabay.com/api/docs/). Pexels is optional, for existing keys only.
