"""
Visuals: licence-clean by construction.
  Order per scene: Pexels video/image (free API) → Pixabay (free API) →
  Wikimedia Commons (no key, free licence) → ORIGINAL Pillow-generated scene.
The generated fallback is the guarantee: it works offline, needs no key, and is
100% copyright-safe (your own graphics). Every asset is recorded in a licence
ledger that lands in the video description as credits.

Never download "free movies/songs" rips or other channels' footage — that is
reused content and ends monetization. This module simply has no such code path.
"""
from __future__ import annotations

import hashlib
import json
import random
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .models import AssetRecord

_FONT_CANDIDATES = [
    "assets/fonts/Inter-Bold.ttf", "assets/fonts/Montserrat-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]


def find_font(pair: int, size: int):
    for p in _FONT_CANDIDATES:
        if Path(p).is_file():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default(size=max(8, size // 4)) if hasattr(ImageFont.load_default(size=10), "size") else ImageFont.load_default()


def _http(url: str, headers: dict | None = None, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "yt-autopilot/1.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
        return r.read()


def _download(url: str, dest: Path) -> bool:
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(_http(url))
        return dest.stat().st_size > 5000
    except Exception:
        return False


def _pexels(query: str, key: str, dest: Path) -> AssetRecord | None:
    if not key:
        return None
    try:
        q = urllib.parse.quote(query)
        d = json.loads(_http(f"https://api.pexels.com/videos/search?query={q}&per_page=3&orientation=landscape",
                             {"Authorization": key}))
        for v in d.get("videos", []):
            for f in v.get("video_files", []):
                if f.get("file_type") == "video/mp4" and f.get("width", 0) >= 1280:
                    if _download(f["link"], dest.with_suffix(".mp4")):
                        return AssetRecord(str(dest.with_suffix(".mp4")), "video", "pexels",
                                           "Pexels License (free, no attribution required)", f["link"])
        d = json.loads(_http(f"https://api.pexels.com/v1/search?query={q}&per_page=3&orientation=landscape",
                             {"Authorization": key}))
        for p in d.get("photos", []):
            url = p["src"]["landscape"]
            if _download(url, dest.with_suffix(".jpg")):
                return AssetRecord(str(dest.with_suffix(".jpg")), "image", "pexels",
                                   "Pexels License (free, no attribution required)", url)
    except Exception:
        return None
    return None


def _pixabay(query: str, key: str, dest: Path) -> AssetRecord | None:
    if not key:
        return None
    try:
        q = urllib.parse.quote(query)
        d = json.loads(_http(f"https://pixabay.com/api/?key={key}&q={q}&image_type=photo&per_page=3&safesearch=true"))
        for h in d.get("hits", []):
            url = h.get("largeImageURL") or h.get("webformatURL")
            if url and _download(url, dest.with_suffix(".jpg")):
                return AssetRecord(str(dest.with_suffix(".jpg")), "image", "pixabay",
                                   "Pixabay Content License (free, no attribution required)", h.get("pageURL", url))
    except Exception:
        return None
    return None


def _wikimedia(query: str, dest: Path) -> AssetRecord | None:
    """Wikimedia Commons — no key needed. Only accepts freely-licensed (CC0/CC-BY/CC-BY-SA) files."""
    try:
        params = urllib.parse.urlencode({
            "action": "query", "format": "json", "generator": "search",
            "gsrsearch": f"{query} filetype:bitmap", "gsrnamespace": "6", "gsrlimit": "5",
            "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": "1920"})
        d = json.loads(_http(f"https://commons.wikimedia.org/w/api.php?{params}"))
        for page in (d.get("query", {}).get("pages") or {}).values():
            info = (page.get("imageinfo") or [{}])[0]
            lic = ((info.get("extmetadata") or {}).get("LicenseShortName") or {}).get("value", "")
            if not lic or not any(k in lic for k in ("CC0", "CC-BY")):
                continue
            if _download(info["thumburl"], dest.with_suffix(".jpg")):
                return AssetRecord(str(dest.with_suffix(".jpg")), "image", "wikimedia",
                                   f"Wikimedia Commons — {lic} (credit in description)", info.get("descriptionurl", ""))
    except Exception:
        return None
    return None


# ── Original generated scenes (always available, always licence-clean) ──────
def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if draw.textlength(trial, font=font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur); cur = w
    if cur:
        lines.append(cur)
    return lines


def generate_scene_image(scene, index: int, dest: Path, size: tuple[int, int], palette: tuple[int, int, int]) -> AssetRecord:
    W, H = size
    rng = random.Random(int(hashlib.sha256(f"{scene.text}:{index}".encode()).hexdigest()[:8], 16))
    base = Image.new("RGB", (W, H), palette)
    px = base.load()
    darker = tuple(max(0, c - 28) for c in palette)
    for y in range(H):  # vertical gradient (row-wise is fast enough at render size)
        t = y / max(H - 1, 1)
        row = tuple(int(darker[c] + (palette[c] - darker[c]) * t) for c in range(3))
        for x in range(0, W, 4):
            for dx in range(4):
                if x + dx < W:
                    px[x + dx, y] = row
    d = ImageDraw.Draw(base, "RGBA")
    accent = (255, 190, 40)
    # seeded decoration: soft circles + rising bars (chart motif suits explainers)
    for _ in range(7):
        cx, cy, r = rng.randint(0, W), rng.randint(0, H // 2), rng.randint(40, 180)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 255, 255, 14))
    bars = 9
    for i in range(bars):
        bh = int(H * 0.10 * (0.4 + rng.random()) * (0.7 + i / bars * 0.6))
        x0 = int(W * 0.68 + i * (W * 0.27 / bars))
        d.rounded_rectangle([x0, H - bh - H // 12, x0 + W // 55, H - H // 12], radius=8, fill=accent + (70,))
    # kicker chip — inside the Ken Burns safe margin (zoom crops ~6% per edge at max)
    margin = 0.13
    kick = f"{index + 1:02d}"
    d.rounded_rectangle([W * margin, H * 0.11, W * margin + W * 0.085, H * 0.11 + H * 0.045], radius=14, fill=accent)
    d.text((W * (margin + 0.0425), H * 0.1325), kick, font=find_font(0, int(H * 0.028)), fill=(18, 18, 18), anchor="mm")
    # headline
    head = find_font(0, int(W * (0.052 if W >= H else 0.075)))
    y = H * 0.21
    for line in _wrap(d, scene.on_screen_text or scene.text[:60], head, int(W * 0.74))[:4]:
        d.text((W * margin, y), line, font=head, fill="white", stroke_width=2, stroke_fill=(0, 0, 0, 120))
        y += head.size * 1.25 if hasattr(head, "size") else H * 0.07
    # NOTE: visual_query is an internal stock-search phrase — never burned into the
    # frame (viewers shouldn't see it, and the caption pill owns the bottom zone).
    dest.parent.mkdir(parents=True, exist_ok=True)
    base.save(dest, quality=92)
    return AssetRecord(str(dest), "image", "generated", "Generated in-house with Pillow — all rights ours", "", index)


def fetch_or_generate(scene, index: int, dest_base: Path, size: tuple[int, int], palette,
                      pexels_key: str = "", pixabay_key: str = "", use_stock: bool = True) -> AssetRecord:
    dest_base = Path(str(dest_base))
    if use_stock:
        for fn in (_pexels, _pixabay):
            rec = fn(scene.visual_query or scene.text[:40], pexels_key or pixabay_key, dest_base) if (
                (fn is _pexels and pexels_key) or (fn is _pixabay and pixabay_key)) else None
            if rec:
                rec.scene_index = index
                return rec
        rec = _wikimedia(scene.visual_query or scene.text[:40], dest_base)
        if rec:
            rec.scene_index = index
            return rec
    rec = generate_scene_image(scene, index, dest_base.with_suffix(".jpg"), size, palette)
    rec.scene_index = index
    return rec
