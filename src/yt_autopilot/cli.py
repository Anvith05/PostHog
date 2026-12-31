"""CLI: yt-autopilot make | approve | upload | list | dashboard | doctor"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import ROOT, Settings


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="yt-autopilot", description="Free end-to-end YouTube automation (human-reviewed).")
    sub = p.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("make", help="topic → script → voice → edit → thumbnails → metadata (dry-run upload)")
    m.add_argument("--topic", default="", help="video topic (omit with --script to use your own script JSON)")
    m.add_argument("--niche", default="explainer", help="finance|technology|history|science|productivity|explainer")
    m.add_argument("--mode", choices=["long", "shorts"], default="long")
    m.add_argument("--voice", default="", help="edge-tts voice, e.g. en-IN-NeerjaNeural (see voiceover.VOICES)")
    m.add_argument("--engine", choices=["auto", "edge-tts", "kokoro", "piper", "placeholder"], default="auto")
    m.add_argument("--script", default="", help="your own script.json (best for monetization: human-written)")
    m.add_argument("--title", default="")
    m.add_argument("--music", default="", help="path to a royalty-free music file you own/licensed (e.g. Pixabay Music)")
    m.add_argument("--no-stock", action="store_true", help="skip stock APIs; use original generated visuals only")
    m.add_argument("--width", type=int, default=0, help="render width (0=auto 1920/1080). Lower = faster smoke tests")
    m.add_argument("--env", default="")

    a = sub.add_parser("approve", help="record human review/approval for a rendered run")
    a.add_argument("run_dir"); a.add_argument("--by", required=True)

    u = sub.add_parser("upload", help="upload an APPROVED run to YouTube (private by default)")
    u.add_argument("run_dir"); u.add_argument("--allow-blockers", action="store_true",
                                             help="bypass compliance/approval gates (not recommended)")

    sub.add_parser("list", help="list runs in the history DB")
    sub.add_parser("doctor", help="check what free tools/keys are available on this machine")

    d = sub.add_parser("dashboard", help="human-review dashboard (needs requirements-dashboard.txt)")
    d.add_argument("--port", type=int, default=8000)

    args = p.parse_args(argv)
    settings = Settings.load(Path(args.env) if getattr(args, "env", "") else None)

    if args.cmd == "doctor":
        return _doctor(settings)
    if args.cmd == "list":
        from .history import History
        runs = History(settings.output_dir / ".history.db").list_runs()
        for r in runs:
            print(f"#{r['id']} {r['created_at']} [{r['niche']}/{r['mode']}] score={r['score']} "
                  f"publishable={bool(r['publishable'])} provider={r['provider']} voice={r['voice']} — {r['topic']}")
        if not runs:
            print("No runs yet. Try: yt-autopilot make --topic \"How index funds work\" --niche finance")
        return 0
    if args.cmd == "dashboard":
        from .app import serve
        serve(settings, args.port)
        return 0
    if args.cmd == "make":
        if not args.topic and not args.script:
            p.error("make needs --topic or --script")
        from .pipeline import make_video
        make_video(settings, args.topic, niche=args.niche, mode=args.mode, voice=args.voice,
                   engine=args.engine, script_file=args.script, use_stock=not args.no_stock,
                   width=args.width or None, music_path=args.music, title_override=args.title)
        return 0
    if args.cmd == "approve":
        from .pipeline import approve
        print(f"Approved: {approve(Path(args.run_dir), args.by)}")
        return 0
    if args.cmd == "upload":
        from .pipeline import upload
        res = upload(Path(args.run_dir), settings, allow_placeholder=args.allow_blockers)
        print(f"Uploaded (private): {res.get('url')} — review in YouTube Studio, then publish.")
        return 0
    return 0


def _doctor(settings: Settings) -> int:
    print("yt-autopilot doctor — what's available here (all free):")
    try:
        from .editor import ffmpeg_exe
        print(f"  ffmpeg:        {ffmpeg_exe()}")
    except Exception as e:
        print(f"  ffmpeg:        MISSING ({e}) — pip install imageio-ffmpeg")
    try:
        import edge_tts  # noqa: F401
        print("  edge-tts:      installed (free neural voices; needs internet to render)")
    except Exception:
        print("  edge-tts:      not installed (pip install -r requirements.txt)")
    try:
        import kokoro  # noqa: F401
        print("  kokoro:        installed (offline voices)")
    except Exception:
        print("  kokoro:        not installed (optional, requirements-voice-optional.txt)")
    try:
        import piper  # noqa: F401
        print("  piper:         installed (offline voices)")
    except Exception:
        print("  piper:         not installed (optional)")
    print(f"  ollama:        {settings.ollama_base_url} model={settings.ollama_model} (start Ollama locally for keyless scripts)")
    for name, val in [("GEMINI_API_KEY", settings.gemini_api_key), ("GROQ_API_KEY", settings.groq_api_key),
                      ("OPENROUTER_API_KEY", settings.openrouter_api_key), ("PEXELS_API_KEY", settings.pexels_api_key),
                      ("PIXABAY_API_KEY", settings.pixabay_api_key)]:
        print(f"  {name:<18} {'set ✓' if val else 'not set (optional)'}")
    print(f"  niches:        {', '.join(settings.niche_names())}")
    print(f"  output dir:    {settings.output_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
