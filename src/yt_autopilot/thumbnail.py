"""
Thumbnails with Pillow — 1280×720, 3 A/B variants per video.
Rules baked in (what actually gets CTR without misleading): 3–5 huge words,
one strong colour pop, high contrast at tiny sizes, readable at 10% size.
Claims check: variants avoid "100%"/fake-number bait unless the title says it.
"""
from __future__ import annotations

import hashlib
import random
import re
from pathlib import Path

from PIL import Image, ImageDraw

from .footage import find_font

STOP = {"the", "a", "an", "how", "what", "why", "does", "do", "is", "are", "to", "of", "and", "in", "on", "for", "you", "your"}


def thumbnail_phrases(title: str, topic: str) -> list[str]:
    words = [w for w in re.findall(r"[A-Za-z0-9']+", title) if w.lower() not in STOP]
    phrases = []
    if len(words) >= 3:
        phrases.append(" ".join(words[:5]).upper())
    key = [w for w in re.findall(r"[A-Za-z0-9']+", topic) if w.lower() not in STOP][:4]
    if key:
        phrases.append(" ".join(key).upper())
    phrases.append((words[0].upper() + " EXPLAINED") if words else "WATCH THIS")
    # dedupe, keep order
    seen, out = set(), []
    for p in phrases:
        if p not in seen:
            seen.add(p); out.append(p)
    return out[:3]


def _render(phrase: str, dest: Path, seed: int, palette: tuple[int, int, int], flip: bool = False) -> Path:
    W, H = 1280, 720
    rng = random.Random(seed)
    img = Image.new("RGB", (W, H), palette)
    d = ImageDraw.Draw(img, "RGBA")
    for y in range(H):
        t = y / H
        row = tuple(int(palette[c] * (1 - 0.35 * t)) for c in range(3))
        d.line([(0, y), (W, y)], fill=row)
    accent = (255, 190, 40) if not flip else (64, 220, 255)
    # giant question/dot motif on one side
    cx = W * 0.80 if not flip else W * 0.18
    d.ellipse([cx - 190, H // 2 - 190, cx + 190, H // 2 + 190], fill=accent + (235,))
    d.ellipse([cx - 120, H // 2 - 120, cx + 120, H // 2 + 120], fill=palette + (255,))
    d.ellipse([cx - 42, H // 2 - 42, cx + 42, H // 2 + 42], fill=accent)
    for _ in range(5):
        x, y, r = rng.randint(0, W), rng.randint(0, H), rng.randint(8, 30)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 60))
    tx = int(W * 0.07) if not flip else int(W * 0.34)
    font = find_font(0, 92)
    words, lines, cur = phrase.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if d.textlength(trial, font=font) <= W * 0.58 or not cur:
            cur = trial
        else:
            lines.append(cur); cur = w
    if cur:
        lines.append(cur)
    y = H * 0.30
    for line in lines[:3]:
        d.text((tx, y), line, font=font, fill="white", stroke_width=6, stroke_fill=(0, 0, 0, 255))
        y += 105
    # accent underline bar
    d.rounded_rectangle([tx, y + 8, tx + 220, y + 26], radius=9, fill=accent)
    dest.parent.mkdir(parents=True, exist_ok=True)
    img.save(dest, "PNG")
    return dest


def make_thumbnails(title: str, topic: str, out_dir: Path, palette: tuple[int, int, int] = (18, 38, 72)) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    phrases = thumbnail_phrases(title, topic)
    seed = int(hashlib.sha256(title.encode()).hexdigest()[:8], 16)
    files = []
    for i, p in enumerate(phrases):
        files.append(_render(p, out_dir / f"thumbnail-{chr(65+i)}.png", seed + i, palette, flip=(i == 1)))
    return files
