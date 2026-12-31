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

## Website on Vercel + Supabase (the `web/` Next.js studio) — how rendering works there
The website **is** deployed on Vercel (project root directory `web/`), and it
works end-to-end (create → render → download MP4) despite serverless limits,
because of this split:

- **Vercel hosts:** the Next.js studio UI + two tiny API routes — `/api/tts`
  (neural voice via Edge TTS WebSocket, Google TTS fallback; seconds per scene)
  and `/api/script` (optional OpenRouter draft when `OPENROUTER_API_KEY` is set).
- **The browser renders:** FFmpeg.wasm + Canvas-generated scenes assemble the
  MP4 locally on the visitor's device (`web/lib/render.js`). No server-time or
  binary-size limits involved, and the file is downloadable immediately.
- **Supabase stores:** `yt_projects` + `yt_videos` rows and finished MP4s in the
  public `yt-renders` storage bucket (schema: `supabase/web_schema.sql`, applied
  to the dedicated `yt-autopilot` project). The browser uses the publishable
  anon key + RLS; the service-role key is never shipped to the web app.
- **Env vars on Vercel:** `NEXT_PUBLIC_SUPABASE_URL`,
  `NEXT_PUBLIC_SUPABASE_ANON_KEY` (publishable key), optional
  `OPENROUTER_API_KEY` / `OPENROUTER_MODEL` (server-only).

Trade-off to know: browser rendering speed depends on the visitor's device
(720p a few minutes; Fast 480p much quicker), and the tab must stay open during
a render. For batch/high-volume work, the Python CLI + GitHub Actions renderer
below remains the heavier-duty path — both share niches, compliance logic and
output formats.

## Docker (reproducible renderer anywhere)
```bash
docker build -t yt-autopilot .
docker run --rm -v "$PWD/output:/app/output" yt-autopilot \
  python -m yt_autopilot make --topic "How index funds work" --niche finance
```
The image installs system ffmpeg + fonts; edge-tts still needs outbound internet at render time.
