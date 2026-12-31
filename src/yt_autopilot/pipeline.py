"""
End-to-end orchestrator:
  topic → script → compliance → voiceover → visuals → captions → edit →
  thumbnails → metadata → REVIEW.md (awaiting human) → [approve] → [upload]

Every stage writes artifacts into output/<slug>/ so a human can inspect, fix,
and resume. Nothing uploads without approval.json.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from . import compliance as C
from .compliance import render_review_markdown
from .config import Settings
from .editor import assemble, duration, render_segment
from .footage import fetch_or_generate
from .history import History
from .metadata import build as build_metadata
from .models import ComplianceIssue
from .script_generator import generate_script, template_ratio
from .storage import sync_run
from .subtitles import caption_cues, write_srt
from .thumbnail import make_thumbnails
from .uploader import dry_run_package, upload as api_upload
from .voiceover import synthesize_scenes


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return "-".join(s.split("-")[:6]) or "video"


def make_video(settings: Settings, topic: str, niche: str = "explainer", mode: str = "long",
               voice: str = "", engine: str = "auto", script_file: str = "",
               use_stock: bool = True, width: int | None = None, music_path: str = "",
               title_override: str = "") -> Path:
    cfg = settings.niche(niche)
    palette = tuple(cfg.get("palette", [18, 38, 72]))
    size = (1080, 1920) if mode == "shorts" else (1920, 1080)
    if width:  # fast/small renders for CI & smoke tests
        size = (width, int(width * size[1] / size[0]))
    size = (size[0] - size[0] % 2, size[1] - size[1] % 2)  # x264/yuv420p requires even dimensions
    voice = voice or cfg.get("voice") or settings.voice

    script = generate_script(settings, topic, niche, mode, script_file)
    if title_override:
        script.title_candidates = [title_override] + [t for t in script.title_candidates if t != title_override]
    slug = slugify(script.title_candidates[0] if script.title_candidates else topic)
    run_dir = settings.output_dir / slug
    (run_dir / "scenes").mkdir(parents=True, exist_ok=True)
    (run_dir / "voice").mkdir(parents=True, exist_ok=True)
    hist = History(settings.output_dir / ".history.db")

    print(f"[1/8] Script ({script.provider}): {len(script.scenes)} scenes, {script.word_count} words")
    (run_dir / "script.json").write_text(json.dumps(script.to_dict(), indent=2), encoding="utf-8")

    print("[2/8] Voiceover (free neural TTS)…")
    voice_engine, audio_paths = synthesize_scenes(
        script.scenes, voice, run_dir / "voice", piper_model=settings.piper_model, engine=engine)
    durations = [duration(p) for p in audio_paths]
    if any(d <= 0 for d in durations):
        durations = [max(d, len(s.text.split()) / 2.6) for d, s in zip(durations, script.scenes)]
    print(f"      engine={voice_engine} voice={voice} total≈{sum(durations):.1f}s")

    print("[3/8] Visuals (stock APIs if keyed, else original generated)…")
    assets = []
    for i, sc in enumerate(script.scenes):
        rec = fetch_or_generate(sc, i, run_dir / "scenes" / f"scene-{i:03d}", size, palette,
                                pexels_key=settings.pexels_api_key, pixabay_key=settings.pixabay_api_key,
                                use_stock=use_stock)
        assets.append(rec.to_dict())
    (run_dir / "assets.json").write_text(json.dumps(assets, indent=2), encoding="utf-8")

    print("[4/8] Compliance check…")
    report = C.evaluate(script, niche_cfg=cfg, assets=assets, voice_engine=voice_engine,
                        prior_shingles=hist.prior_shingles(), template_ratio=template_ratio(script))
    (run_dir / "compliance.json").write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
    (run_dir / "REVIEW.md").write_text(render_review_markdown(script, report), encoding="utf-8")
    print(f"      score={report.score}/100 blockers={len(report.publish_blockers)} warnings={len(report.warnings)}")

    print("[5/8] Captions…")
    cues = caption_cues(script.scenes, durations)
    write_srt(cues, run_dir / "subtitles.srt")

    print("[6/8] Editing (ffmpeg: Ken Burns + captions + loudnorm)…")
    segments = []
    for i, (sc, ap, dur) in enumerate(zip(script.scenes, audio_paths, durations)):
        seg = render_segment(Path(assets[i]["path"]), ap, run_dir / "scenes" / f"seg-{i:03d}.mp4",
                             size, dur, zoom_in=(i % 2 == 0), caption_dir=run_dir / "scenes", scene_text=sc.text)
        segments.append(seg)
    music = music_path or settings.music_path
    final = assemble(segments, run_dir, music_path=music)
    shutil.copyfile(final, run_dir / "final.mp4") if final != run_dir / "final.mp4" else None

    print("[7/8] Thumbnails + metadata…")
    thumbs = make_thumbnails(script.title_candidates[0], script.topic or topic, run_dir / "thumbnails", palette) if mode != "shorts" else []
    meta = build_metadata(script, cfg, durations, assets, voice_engine, mode)
    (run_dir / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    print("[8/8] Upload package (DRY RUN — approve first, then `yt-autopilot upload`)…")
    dry_run_package(run_dir / "final.mp4", thumbs[0] if thumbs else None, meta, run_dir)
    hist.record(slug, script, mode, voice_engine, report)
    sync_run(settings, slug, script, meta, report, run_dir)
    print(f"\n✅ Ready for HUMAN REVIEW: {run_dir}")
    print(f"   Watch:  {run_dir / 'final.mp4'}")
    print(f"   Review: {run_dir / 'REVIEW.md'}")
    if report.publish_blockers:
        print("   ⛔ Blockers must be fixed before approval (see REVIEW.md).")
    return run_dir


def approve(run_dir: Path, by: str) -> Path:
    d = {"approved_by": by, "human_review_confirmed": True,
         "note": "I watched/read the video, fixed blockers, checked credits/disclaimer/AI disclosure."}
    p = Path(run_dir) / "approval.json"
    p.write_text(json.dumps(d, indent=2), encoding="utf-8")
    return p


def upload(run_dir: Path, settings: Settings, allow_placeholder: bool = False) -> dict:
    run_dir = Path(run_dir)
    report_j = json.loads((run_dir / "compliance.json").read_text(encoding="utf-8"))
    blockers = report_j.get("publish_blockers", [])
    if blockers and not allow_placeholder:
        codes = ", ".join(b["code"] for b in blockers)
        raise RuntimeError(f"Compliance blockers prevent upload: {codes}. Fix them (see REVIEW.md) or pass --allow-blockers at your own risk — we strongly advise against it.")
    if not (run_dir / "approval.json").is_file() and not allow_placeholder:
        raise RuntimeError("No human approval found. Run `yt-autopilot approve <dir> --by <name>` after watching the video.")
    meta = json.loads((run_dir / "metadata.json").read_text(encoding="utf-8"))
    meta["privacy_status"] = settings.yt_privacy or "private"
    thumbs = sorted((run_dir / "thumbnails").glob("thumbnail-*.png")) if (run_dir / "thumbnails").is_dir() else []
    return api_upload(run_dir / "final.mp4", thumbs[0] if thumbs else None, meta,
                      settings.yt_client_secrets, settings.yt_token_file)
