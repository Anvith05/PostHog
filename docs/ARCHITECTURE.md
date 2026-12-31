# Architecture

```
                ┌──────────── yt-autopilot ────────────┐
 topic/script → │ script_generator (Ollama→Gemini→     │ → script.json
                │  Groq→OpenRouter→template)            │
                │        ↓                              │
                │ compliance (history fingerprints,     │ → compliance.json, REVIEW.md
                │  claims, licences, template ratio)    │
                │        ↓                              │
                │ voiceover (edge-tts→Kokoro→Piper→     │ → voice/scene-NNN.wav
                │  placeholder)                         │
                │        ↓                              │
                │ footage (Pexels→Pixabay→Wikimedia→    │ → scenes/*.jpg|mp4, assets.json (licence ledger)
                │  Pillow-generated)                    │
                │        ↓                              │
                │ subtitles (timed SRT + caption PNGs)  │ → subtitles.srt
                │        ↓                              │
                │ editor (ffmpeg zoompan + overlays +   │ → scenes/seg-NNN.mp4 → final.mp4 (-16 LUFS)
                │  concat + loudnorm)                   │
                │        ↓                              │
                │ thumbnail (Pillow 1280×720 ×3)        │ → thumbnails/
                │ metadata (chapters/tags/credits/      │ → metadata.json
                │  disclaimer/disclosure)               │
                │        ↓                              │
                │ uploader (dry-run package → private   │ → upload_package.json → YouTube (gated)
                │  API upload after approval.json)      │
                └───────────────────────────────────────┘
   history.py (SQLite fingerprints) guards every new script. app.py = FastAPI review queue.
   storage.py optionally mirrors run metadata to Supabase (REST, no SDK).
```

## Design choices worth knowing

- **Per-scene TTS + measured durations** → caption timing is accurate without
  running Whisper; Whisper is an optional refinement, not a dependency.
- **ffmpeg directly, not moviepy** → fewer version breaks, bundled binary via
  `imageio-ffmpeg`, predictable zoompan/overlay/loudnorm graphs. moviepy remains
  a fine alternative if you prefer a Pythonic editor API.
- **Generated visuals as the universal fallback** → the pipeline *always*
  completes (offline, no keys, licence-clean). Stock APIs upgrade visuals when
  keys exist; generated scenes are still 100% ours to monetize.
- **Stdlib HTTP everywhere** (urllib) → core deps are only Pillow, imageio-ffmpeg,
  edge-tts. FastAPI/google-client/Kokoro/faster-whisper are guarded OPTIONALS.
- **Private-first, approval-gated upload** is a compliance feature, not a bug:
  unattended public publishing is how channels get terminated.

## Module map (`src/yt_autopilot/`)

| File | Responsibility |
|---|---|
| `config.py` | .env loading, settings, niche recipes (`config/niches.json`) |
| `models.py` | Scene / VideoScript / AssetRecord / ComplianceReport |
| `script_generator.py` | LLM provider chain + offline template writer |
| `compliance.py` | Policy engine + REVIEW.md renderer |
| `voiceover.py` | edge-tts / Kokoro / Piper / placeholder chain |
| `footage.py` | Stock fetchers + Pillow scene generator |
| `subtitles.py` | SRT writer, caption-pill PNGs, optional Whisper refine |
| `editor.py` | ffmpeg segments, concat, music bed, loudnorm |
| `thumbnail.py` | 3 A/B thumbnail variants |
| `metadata.py` | Title/description/chapters/tags/disclaimer/disclosure |
| `uploader.py` | YouTube API v3 resumable upload + dry-run package |
| `history.py` | SQLite back-catalogue fingerprints |
| `pipeline.py` | Orchestration, approve gate, upload gate |
| `cli.py` / `app.py` | `yt-autopilot` CLI / FastAPI review dashboard |
| `storage.py` | Optional Supabase REST sync |
