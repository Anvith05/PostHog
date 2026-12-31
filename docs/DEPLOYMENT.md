# Deployment — where each piece should (and shouldn't) run

## Recommended: your own machine (the renderer)
Video rendering needs ffmpeg + TTS + minutes of CPU. That's a laptop/PC job.
`pip install -r requirements.txt` and run the CLI. This is the intended setup
and costs $0.

## Free cloud rendering: GitHub Actions (included)
`.github/workflows/render-on-demand.yml` — trigger it manually, enter a topic/niche/voice,
download the finished run as a workflow artifact (final.mp4, thumbnails, SRT, REVIEW.md).
GitHub-hosted runners have internet, so edge-tts works there. Add repo secrets
(`GEMINI_API_KEY`, `PEXELS_API_KEY`, …) if you want LLM scripts/stock in CI.
Free-tier minutes are generous for a few videos/week; long renders eat them, so
prefer local rendering for daily volume.

## Dashboard hosting
`yt-autopilot dashboard` (FastAPI, port 8000) is a review UI over local `output/`.
Run it on the same machine that renders, or a tiny VM. Bind is `0.0.0.0` for preview proxies.

## Supabase (optional metadata mirror)
Local SQLite (`output/.history.db`) is the source of truth. To also mirror run
metadata to Supabase:
1. Create a project at https://supabase.com (free tier) — **use a dedicated project**,
   not an unrelated app's database.
2. SQL Editor → paste `supabase/schema.sql` → Run. It creates `yt_runs` (+RLS,
   service-role only) and a private `yt-renders` storage bucket.
3. Set `SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY` in `.env` (service key stays
   server-side only — never ship it to a browser).
`storage.sync_run()` then upserts one row per render. Failures are silent — rendering never depends on it.

## Vercel — honest limitations
Vercel is excellent for static/Next.js front-ends, but it is the **wrong place to render video**:
serverless functions have short timeouts, size limits, and no persistent disk, and
ffmpeg+TTS renders take minutes. Sensible split if you want Vercel in the picture:
- **Vercel:** a public landing/channel page or a read-only stats dashboard (static).
- **Your machine / GitHub Actions / a small VM:** rendering + upload.
- **Supabase:** shared run metadata between the two.
Do not try to force ffmpeg into a Vercel function; you'll fight the platform instead of making videos.

## Docker (reproducible renderer anywhere)
```bash
docker build -t yt-autopilot .
docker run --rm -v "$PWD/output:/app/output" yt-autopilot \
  python -m yt_autopilot make --topic "How index funds work" --niche finance
```
The image installs system ffmpeg + fonts; edge-tts still needs outbound internet at render time.
