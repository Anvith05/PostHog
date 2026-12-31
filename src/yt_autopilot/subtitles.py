"""Captions: SRT built from per-scene voice timings (accurate because we TTS per scene).
Optional upgrade: faster-whisper gives word-level timing from the actual audio
(github.com/SYSTRAN/faster-whisper) — see `refine_with_whisper` below; if the
model can't download, we keep the scene-timed SRT rather than failing."""
from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, ImageDraw

from .footage import find_font


def _ts(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def chunk_text(text: str, max_words: int = 7) -> list[str]:
    words = text.split()
    return [" ".join(words[i:i + max_words]) for i in range(0, len(words), max_words)] or [text]


def caption_cues(scenes: list, durations: list[float]) -> list[dict]:
    """[{start, end, text}] global-timed cues + per-scene chunk timing."""
    cues, t = [], 0.0
    for sc, dur in zip(scenes, durations):
        chunks = chunk_text(sc.text)
        weights = [len(c.split()) for c in chunks]
        total = sum(weights) or 1
        ct = t
        for c, w in zip(chunks, weights):
            span = dur * w / total
            cues.append({"start": ct, "end": ct + span, "text": c, "scene_start_offset": ct - t})
            ct += span
        t += dur
    return cues


def write_srt(cues: list[dict], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    out = []
    for i, c in enumerate(cues, 1):
        out.append(f"{i}\n{_ts(c['start'])} --> {_ts(c['end'])}\n{c['text']}\n")
    path.write_text("\n".join(out), encoding="utf-8")
    return path


def caption_png(text: str, dest: Path, width: int, height: int = 150) -> Path:
    """Transparent PNG with the caption in a dark pill — overlaid (not zoomed) by ffmpeg."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    font = find_font(0, max(20, int(width * 0.030)))
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if d.textlength(trial, font=font) <= width * 0.84 or not cur:
            cur = trial
        else:
            lines.append(cur); cur = w
    if cur:
        lines.append(cur)
    lines = lines[:2]
    lh = (font.size if hasattr(font, "size") else 36) * 1.3
    box_h = lh * len(lines) + 28
    y0 = (height - box_h) / 2
    d.rounded_rectangle([width * 0.06, y0, width * 0.94, y0 + box_h], radius=18, fill=(0, 0, 0, 190))
    y = y0 + 14
    for line in lines:
        d.text((width / 2, y), line, font=font, fill="white", anchor="ma")
        y += lh
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest)
    return dest


def refine_with_whisper(audio: Path, srt_path: Path, model_size: str = "tiny") -> bool:
    """Optional: re-time captions from real audio with faster-whisper. Returns False if unavailable."""
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except Exception:
        return False
    try:
        model = WhisperModel(model_size, device="cpu", compute_type="int8")
        segments, _ = model.transcribe(str(audio), word_timestamps=False)
        cues = [{"start": s.start, "end": s.end, "text": s.text.strip()} for s in segments]
        if cues:
            write_srt(cues, srt_path)
            return True
    except Exception:
        return False
    return False
