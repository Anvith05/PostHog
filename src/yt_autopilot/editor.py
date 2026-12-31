"""
Video editor — ffmpeg (OSS) driven directly. No paid NLE, no moviepy version hell.
Per scene: Ken Burns zoompan over the visual + timed caption-pill overlays + scene voice.
Then concat → optional royalty-free music bed (user-supplied file only) → loudnorm
to YouTube's -16 LUFS (integrated) target → H.264/AAC mp4 with faststart for upload.

ffmpeg resolution order: $YT_FFMPEG → system ffmpeg → imageio-ffmpeg's bundled
static binary (pip package, works with zero system installs).
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from .subtitles import caption_png, chunk_text


def ffmpeg_exe() -> str:
    env = os.getenv("YT_FFMPEG", "")
    if env and Path(env).is_file():
        return env
    import shutil
    if shutil.which("ffmpeg"):
        return "ffmpeg"
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def duration(path: Path) -> float:
    r = subprocess.run([ffmpeg_exe(), "-i", str(path)], capture_output=True, text=True, timeout=60)
    m = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", r.stderr or "")
    if not m:
        return 0.0
    h, mn, s = m.groups()
    return int(h) * 3600 + int(mn) * 60 + float(s)


def _run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({cmd[1] if len(cmd) > 1 else ''}):\n{(r.stderr or '')[-2500:]}")


def render_segment(visual: Path, audio: Path, seg_out: Path, size: tuple[int, int],
                   dur: float, zoom_in: bool = True, caption_dir: Path | None = None,
                   scene_text: str = "") -> Path:
    W, H = size
    fps, frames = 30, max(30, int(dur * 30))
    seg_out.parent.mkdir(parents=True, exist_ok=True)
    is_video = visual.suffix.lower() in (".mp4", ".mov", ".webm", ".mkv")
    cmd = [ffmpeg_exe(), "-y"]
    inputs: list[str] = []
    if is_video:
        cmd += ["-stream_loop", "-1", "-i", str(visual)]
        vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={fps},setsar=1,format=yuv420p"
        fc_v = f"[0:v]{vf}[v0]"
        next_label = "v0"
    else:
        cmd += ["-loop", "1", "-framerate", str(fps), "-i", str(visual)]
        # Subtle Ken Burns (max 1.12x). A stronger zoom crops the baked-in headline
        # at the frame edges — slides keep text inside a safe margin (see footage.py).
        if zoom_in:
            z = "min(1+0.00035*on,1.12)"
        else:
            z = "max(1.12-0.00035*on,1.0)"
        fc_v = (f"[0:v]scale=1920:1920,zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                f":d={frames}:s={W}x{H}:fps={fps},setsar=1,format=yuv420p[v0]")
        next_label = "v0"
    # caption overlays (static, timed within the segment)
    caption_inputs: list[tuple[float, float]] = []
    if caption_dir and scene_text:
        chunks = chunk_text(scene_text)
        weights = [len(c.split()) for c in chunks]
        total = sum(weights) or 1
        t = 0.0
        for i, (c, w) in enumerate(zip(chunks, weights)):
            span = dur * w / total
            p = caption_png(c, caption_dir / f"cap-{seg_out.stem}-{i:02d}.png", W)
            caption_inputs.append((t, t + span))
            cmd += ["-loop", "1", "-framerate", str(fps), "-i", str(p)]
            t += span
    audio_idx = 1 + len(caption_inputs)
    cmd += ["-i", str(audio)]
    filters = [fc_v]
    cur = next_label
    for i, (a, b) in enumerate(caption_inputs):
        out = f"v{i+1}"
        filters.append(f"[{cur}][{i+1}:v]overlay=0:{H-170}:enable='between(t,{a:.2f},{b:.2f})'[{out}]")
        cur = out
    cmd += ["-filter_complex", ";".join(filters), "-map", f"[{cur}]", "-map", f"{audio_idx}:a",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-t", f"{dur:.2f}", "-shortest", str(seg_out)]
    _run(cmd)
    return seg_out


def assemble(segments: list[Path], work_dir: Path, music_path: str = "") -> Path:
    """Concat segments, mix optional music bed, loudnorm to -16 LUFS, faststart MP4."""
    list_file = work_dir / "concat.txt"
    list_file.parent.mkdir(parents=True, exist_ok=True)
    list_file.write_text("".join(f"file '{Path(p).resolve()}'\n" for p in segments), encoding="utf-8")
    joined = work_dir / "joined.mp4"
    _run([ffmpeg_exe(), "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-ar", "44100", str(joined)])
    final = work_dir / "final.mp4"
    # YouTube-recommended 48kHz AAC + -16 LUFS integrated loudness (loudnorm resamples internally, so force 48k after it)
    loud = "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000"
    if music_path and Path(music_path).is_file():
        # Music bed at low level under the voice, then loudnorm the mix.
        _run([ffmpeg_exe(), "-y", "-i", str(joined), "-stream_loop", "-1", "-i", music_path,
              "-filter_complex",
              "[0:a]volume=1.0[voice];[1:a]volume=0.10[mus];[voice][mus]amix=inputs=2:duration=first:dropout_transition=2[mix];[mix]" + loud + "[aout]",
              "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
              "-movflags", "+faststart", "-shortest", str(final)])
    else:
        _run([ffmpeg_exe(), "-y", "-i", str(joined), "-filter:a", loud, "-c:v", "copy",
              "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", str(final)])
    return final
