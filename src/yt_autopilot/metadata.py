"""SEO metadata package: titles, description with chapters + credits + disclosures, tags."""
from __future__ import annotations

import re

from .models import VideoScript


def _fmt_ts(sec: float) -> str:
    sec = int(sec)
    h, r = divmod(sec, 3600); m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def chapters(script: VideoScript, durations: list[float]) -> list[tuple[str, str]]:
    out, t = [], 0.0
    for sc, dur in zip(script.scenes, durations):
        if sc.chapter:
            out.append((_fmt_ts(t), sc.chapter))
        t += dur
    if not out:
        out = [("0:00", "Introduction")]
    return out


def build(script: VideoScript, niche_cfg: dict, durations: list[float], assets: list[dict],
          voice_engine: str, mode: str = "long") -> dict:
    title = script.title_candidates[0] if script.title_candidates else script.topic
    ch = chapters(script, durations)
    credits = [a for a in assets if a.get("url")]
    lines = [script.description_draft.strip()] if script.description_draft else []
    lines += [
        f"🎯 {script.topic}",
        "",
        "Chapters:",
        *[f"{ts} {name}" for ts, name in ch],
        "",
        "Sources & further reading:",
        *([f"- {s}" for s in script.sources] or ["- (add source URLs here before publishing — good for credibility and review)"]),
    ]
    if credits:
        lines += ["", "Footage/image credits (licence ledger):",
                  *[f"- {a['source']}: {a['url']} — {a['license']}" for a in credits][:20]]
    if niche_cfg.get("disclaimer_required"):
        lines += ["", f"⚠️ Disclaimer: {niche_cfg.get('disclaimer', 'Educational content only — not professional advice.') }"]
    if voice_engine and voice_engine != "placeholder":
        lines += ["", "🎙️ Disclosure: narration uses a synthetic AI neural voice (free open-source TTS). "
                     "This video is marked as containing synthetic media in YouTube Studio."]
    lines += ["", "Made with yt-autopilot (free, open-source pipeline) + human review before publishing."]
    # tags: whole phrases (topic, titles) + niche phrases — YouTube allows ~500 chars total
    tags, seen = [], set()
    candidates = [script.topic] + list(script.title_candidates) + [niche_cfg.get("label", ""), "explained", "beginners guide"]
    for cand in candidates:
        t = re.sub(r"\s+", " ", cand).strip().lower()
        if 3 <= len(t) <= 60 and t not in seen:
            seen.add(t); tags.append(t)
    tags = tags[:15]
    return {
        "title": title[:100],
        "title_candidates": script.title_candidates,
        "description": "\n".join([l for l in lines if l is not None]),
        "tags": tags[:25],
        "category_id": niche_cfg.get("category_id", "27"),
        "made_for_kids": False,
        "contains_synthetic_media": voice_engine not in ("", "placeholder"),
        "privacy_status": "private",
        "chapters": [{"time": t, "title": n} for t, n in ch],
        "mode": mode,
        "language": "en",
    }
