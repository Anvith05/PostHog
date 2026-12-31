# 🎬 yt-autopilot — free end-to-end YouTube automation you can actually monetize

Topic in → researched script → human-like voiceover → edited video with captions →
thumbnails → SEO metadata → **human review** → private upload. Every step uses
**free / open-source** tools. No paid APIs required to render a video.

```
yt-autopilot make --topic "How index funds work" --niche finance
                                  │
  script (Ollama/Gemini/Groq/OpenRouter free, or your own) 
    → compliance check (originality, claims, licences) 
      → voiceover (edge-tts neural voices, free) 
        → visuals (Pexels/Pixabay/Wikimedia free APIs, or generated) 
          → ffmpeg edit (Ken Burns, burned captions, -16 LUFS) 
            → thumbnails (1280×720, 3 variants) + metadata/chapters/SRT 
              → REVIEW.md → you watch it → yt-autopilot approve → yt-autopilot upload (private)
```

> ⚠️ **Read this first — monetization honesty.** Nobody can guarantee YouTube
> monetization, and a fully unattended “upload bot” posting templated AI
> slideshows is exactly what YouTube now rejects under its reused-content /
> mass-produced-content rules. This project therefore automates the *drudgery*
> (script draft, voice, edit, captions, thumbnails, metadata) and **forces a
> human watch-and-approve step** before anything publishes. That human creative
> input — accurate script, your examples/opinions, matched footage — is what
> makes a channel eligible. See [docs/COMPLIANCE.md](docs/COMPLIANCE.md).

## Quickstart (free forever, ~3 minutes)

```bash
git clone https://github.com/Anvith05/PostHog.git yt-autopilot
cd yt-autopilot
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt                        # Pillow + ffmpeg (bundled) + edge-tts. $0.
cp .env.example .env                                   # optional keys — video renders with none set

yt-autopilot doctor                                    # what's available on this machine
yt-autopilot make --topic "How index funds work for beginners" --niche finance
```

On a machine **with internet**, that uses a real neural voice
(`en-IN-NeerjaNeural` by default). Offline/sandboxed, it renders with a silent
placeholder voice — and the compliance engine **blocks** that from ever being
uploaded, so you can't publish a silent video by accident.

Outputs land in `output/<slug>/`: `final.mp4`, `subtitles.srt` (upload as
captions!), `thumbnails/thumbnail-A/B/C.png`, `metadata.json`, `script.json`,
`assets.json` (licence ledger), `compliance.json`, `REVIEW.md`, `upload_package.json`.

Then:

```bash
cat output/how-index-funds-work*/REVIEW.md             # read the blockers list
# ...watch final.mp4, fix the script/footage if needed, re-run...
yt-autopilot approve output/how-index-funds-work-beginner-friendly --by "Your Name"
yt-autopilot upload  output/how-index-funds-work-beginner-friendly   # needs YouTube API setup, docs/YOUTUBE_API_SETUP.md
```

Shorts (`--mode shorts`, 1080×1920, <60s) work the same way.

## 🌐 Website (Vercel + Supabase) — easiest way to use it

The `web/` Next.js studio is deployed on Vercel with data in Supabase:

1. Type a topic → pick niche/voice/quality → **Generate script draft**
2. Edit scenes in your own words (compliance check updates live)
3. **Render video** — neural voiceover + visuals + captions assemble **in your browser** (FFmpeg.wasm), then **Download MP4** (+ .srt captions + thumbnail PNG)
4. Finished videos auto-save to your Supabase library (`yt_projects` / `yt_videos` + `yt-renders` storage) for re-download anytime

```bash
cd web && cp .env.example .env.local   # fill Supabase URL + publishable anon key
npm install && npm run dev             # http://localhost:3000
```

Optional: set `OPENROUTER_API_KEY` (free models) for AI script drafts; without it the built-in draft writer is used. See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for the Vercel/Supabase split and why rendering runs in the browser.

## The free stack (no card, no per-video fees)

| Stage | Tool (open-source / free tier) | Why |
|---|---|---|
| Script LLM | [Ollama](https://github.com/ollama/ollama) local · Gemini free tier · Groq free tier · OpenRouter `:free` models | Keyless local option + 3 free cloud fallbacks + offline template writer (flagged, never publishable untouched) |
| Voiceover | [edge-tts](https://github.com/rany2/edge-tts) neural voices (free, no key) · [Kokoro-82M](https://github.com/hexgrad/kokoro) offline · [Piper](https://github.com/rhasspy/piper) offline | Most human-sounding free voices that exist; Indian/US/British English |
| Editing | ffmpeg (bundled via `imageio-ffmpeg` — no system install) | Ken Burns, caption burn-in, music bed, loudnorm -16 LUFS |
| Captions | Built-in SRT from voice timings · optional [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | Upload `.srt` as YouTube captions + burned-in pills for retention |
| Footage | Pexels & Pixabay free APIs · Wikimedia Commons (no key) · Pillow-generated scenes | Licence-clean by construction; every asset logged for description credits |
| Thumbnails | Pillow templates, 1280×720 ×3 variants | A/B test in YouTube Studio |
| Upload | YouTube Data API v3 (free quota) | Resumable upload, **private by default**, AI-disclosure flag set |
| Dashboard | FastAPI review queue (optional) | Watch → approve/reject before publishing |
| Cloud render | GitHub Actions workflow included | Free minutes render videos; artifacts download the MP4 |
| Data | SQLite locally · optional Supabase sync (`supabase/schema.sql`) | Duplicate-script history + run tracking |

## Monetization guardrails built in

- **Duplicate/reused-content check** — every script is fingerprinted against
  your back-catalogue; near-duplicates are blocked.
- **Mass-production blockers** — untouched template scripts, placeholder voice,
  unlicensed assets, “guaranteed rich”/cure claims are hard blockers.
- **Licence ledger** — every visual/music asset records source + licence and is
  written into the description credits automatically.
- **AI disclosure** — `containsSyntheticMedia` set on upload; disclosure line in
  the description when a synthetic voice is used.
- **Human-in-the-loop** — upload refuses to run without `approval.json`.
- **YMYL disclaimers** — finance/health niches get an educational disclaimer in
  metadata automatically.
- **Private-first publishing** — uploads land private; you review in Studio,
  then publish.

## Niches & options

`finance · technology · history · science · productivity · explainer`
(`config/niches.json` — copy one to make your own channel recipe).

```bash
yt-autopilot make --topic "…" --niche science --mode shorts --voice en-GB-SoniaNeural
yt-autopilot make --topic "…" --niche finance --music assets/music/lofi.mp3   # royalty-free music YOU supply
yt-autopilot make --script examples/human-script.example.json --niche finance # your own best script
yt-autopilot make --topic "…" --engine kokoro                                # fully offline voice (optional install)
yt-autopilot dashboard                                                       # http://localhost:8000 review queue
```

**Best-practice workflow for monetization:** let an LLM draft, then spend
10–15 minutes rewriting with your own examples, opinions and sources. The
human layer is not optional garnish — it is the eligibility criterion.

## Docs

- [docs/COMPLIANCE.md](docs/COMPLIANCE.md) — YouTube Partner Program, reused-content & AI-disclosure rules, and exactly how this pipeline maps to them
- [docs/YOUTUBE_API_SETUP.md](docs/YOUTUBE_API_SETUP.md) — free Google Cloud project → OAuth → upload (15 min, screenshots-in-words)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — module map & data flow
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — local · GitHub Actions · Docker · Supabase · Vercel (what can/can't render serverlessly)

## Tests

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
# 13 tests: compliance blockers, thumbnail size, SRT format, full offline pipeline smoke render
```

MIT licensed. Built for legitimate faceless-educational channels — not for
spam, re-uploading others' content, or cloning anyone's voice.
