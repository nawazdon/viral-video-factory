# Viral Video Factory (Free-tier starter)

A mobile-manageable GitHub Actions workflow that researches RSS/news trends, asks Groq for a short Urdu/Hindi script, creates narration with Edge TTS, downloads optional Pexels stock clips, and renders a vertical MP4 with FFmpeg.

## Important limits
- This is an automated *starter*, not a guaranteed viral-content machine.
- GitHub Actions scheduled runs are best-effort, may be delayed, and public-repo schedules have usage/security caveats. Do not rely on it for 24/7 service.
- Groq, Pexels and GitHub free tiers have quotas and can change.
- RSS trend selection is a lightweight proxy for trends, not authenticated Instagram/YouTube trend analytics.
- No auto-posting is enabled. Review the MP4 before publishing. This avoids accidental misinformation/copyright issues and avoids storing social account credentials.
- Pexels footage is optional; source/creator credits are included in publishing.txt where available. If the API key is missing or no clips are found, the video uses generated text cards.
- Generated narration uses Edge TTS; it is an unofficial client of Microsoft's online speech service and may change.

## 1. Create accounts on your Android phone
1. GitHub: https://github.com
2. Groq Console: https://console.groq.com/keys (create an API key)
3. Pexels API: https://www.pexels.com/api/ (request a free API key; optional)

## 2. Put files in a GitHub repository
1. On GitHub, create a new repository named `viral-video-factory`.
2. Upload the contents of this ZIP (not the ZIP itself) to the repository root.
3. Open **Settings → Secrets and variables → Actions → New repository secret**.
4. Add:
   - `GROQ_API_KEY` = your Groq API key
   - `PEXELS_API_KEY` = your Pexels API key (optional)
5. Open **Actions** and enable workflows if GitHub asks.

## 3. Run it
- Open **Actions → Build daily Urdu-Hindi Short → Run workflow → Run workflow**.
- It will also be scheduled daily at 04:17 UTC (09:17 Pakistan time), subject to GitHub scheduling delays.
- Open the completed run → **Artifacts** → download `viral-short-...`.
- On Android, extract the artifact ZIP and play `video.mp4`.

## 4. Customize
Edit `config.json`:
- `duration_seconds`: target duration (30–60 recommended)
- `voice`: `hi-IN-SwaraNeural` (female Hindi) or `hi-IN-MadhurNeural` (male Hindi). This starter writes conversational Hindustani in Devanagari and uses a Hindi voice; it is not a full Urdu Nastaliq voice workflow.
- `max_topics`: number of RSS candidates to evaluate.

## What the workflow does
- Reads Google News RSS feeds for broad categories in Pakistan, India and the US. This is a news/trending proxy, not direct Instagram or YouTube trend analytics.
- Uses Groq to rank/select a topic and write a factual, short script in simple Urdu/Hindi.
- Creates narration using Edge TTS.
- Fetches relevant Pexels clips when configured; otherwise builds animated-style title/scene cards using FFmpeg.
- Renders `video.mp4`, `script.json`, and `captions.srt`.

## Safety/editorial rules
The prompt instructs the model not to invent facts, to avoid unverified casualty figures, and to flag claims that need verification. Still, AI output can be wrong. Verify sensitive/current claims before publishing. This starter does not create political persuasion, financial recommendations, medical advice, or fabricated breaking-news claims by design.

## Troubleshooting
- **Groq 401/403**: create a new key and replace the GitHub secret.
- **No Pexels footage**: confirm the key; the workflow falls back to title cards.
- **No topics**: rerun later; RSS feeds can temporarily fail.
- **No audio/video**: inspect the failed GitHub Actions step logs.
