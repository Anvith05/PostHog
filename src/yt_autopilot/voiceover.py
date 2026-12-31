"""
Human-like voiceover — free engines, in order:
  1. edge-tts  (https://github.com/rany2/edge-tts) — Microsoft neural voices, FREE, no API key.
     This is the best quality/cost ratio that exists without paying: en-IN-NeerjaNeural etc.
     Needs internet on the machine doing the render.
  2. Kokoro-TTS (https://github.com/hexgrad/kokoro) — fully offline, very human, if installed.
  3. Piper TTS (https://github.com/rhasspy/piper) — fully offline CPU TTS, if a voice model is set.
  4. Placeholder — a correctly-timed silent tone per scene so the edit/captions still render.
     The compliance engine BLOCKS uploading a placeholder video. Never publish it.

IMPORTANT on voice cloning: we only use stock neural voices shipped by these OSS tools.
Cloning a real person's voice (incl. celebrities) without consent violates YouTube policy
and, in many places, the law — the compliance engine blocks scripts asking for it.
"""
from __future__ import annotations

import asyncio
import shutil
import subprocess
import wave
from pathlib import Path

# Curated free neural voices (edge-tts). IN English first for this channel's audience.
VOICES = {
    "en-IN-NeerjaNeural": "Indian English, female",
    "en-IN-PrabhatNeural": "Indian English, male",
    "en-US-JennyNeural": "US English, female",
    "en-US-ChristopherNeural": "US English, male",
    "en-GB-SoniaNeural": "British English, female",
    "en-GB-RyanNeural": "British English, male",
}


def _edge_tts(text: str, voice: str, out: Path) -> bool:
    import edge_tts  # guarded: only installed from requirements.txt

    async def _run() -> None:
        await edge_tts.Communicate(text, voice).save(str(out))

    try:
        asyncio.run(_run())
        return out.is_file() and out.stat().st_size > 1000
    except Exception:
        return False


def _kokoro(text: str, out_wav: Path) -> bool:
    try:
        import soundfile as sf  # type: ignore
        from kokoro import KPipeline  # type: ignore
    except Exception:
        return False
    try:
        pipe = KPipeline(lang_code="a")
        chunks = []
        for _, _, audio in pipe(text, voice="af_heart"):
            chunks.append(audio)
        if not chunks:
            return False
        import numpy as np  # kokoro dep
        sf.write(str(out_wav), np.concatenate(chunks), 24000)
        return out_wav.is_file() and out_wav.stat().st_size > 1000
    except Exception:
        return False


def _piper(text: str, model: str, out_wav: Path) -> bool:
    exe = shutil.which("piper")
    bin_dir = Path(__file__).resolve().parents[2] / ".venv" / "bin" / "piper"
    if not exe and bin_dir.is_file():
        exe = str(bin_dir)
    if not exe or not model or not Path(model).is_file():
        return False
    try:
        r = subprocess.run([exe, "--model", model, "--output_file", str(out_wav)],
                           input=text.encode(), capture_output=True, timeout=180)
        return r.returncode == 0 and out_wav.is_file() and out_wav.stat().st_size > 1000
    except Exception:
        return False


def _placeholder_wav(text: str, out_wav: Path, wps: float = 2.6) -> None:
    """Correctly-timed silent WAV (44.1kHz mono 16-bit) so timings/captions are real."""
    duration = max(1.2, len(text.split()) / wps)
    sr, frames = 44100, int(duration * 44100)
    with wave.open(str(out_wav), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(b"\x00\x00" * frames)


def synthesize_scenes(scenes: list, voice: str, work_dir: Path, piper_model: str = "",
                      engine: str = "auto") -> tuple[str, list[Path]]:
    """Returns (engine_used, [audio_path per scene]). engine: auto|edge-tts|kokoro|piper|placeholder."""
    work_dir.mkdir(parents=True, exist_ok=True)
    chosen = engine
    order = ["edge-tts", "kokoro", "piper"] if engine == "auto" else [engine]
    used: str | None = None

    def synth_one(text: str, out: Path, eng: str) -> bool:
        if eng == "edge-tts":
            return _edge_tts(text, voice, out.with_suffix(".mp3")) and _to_wav(out.with_suffix(".mp3"), out)
        if eng == "kokoro":
            return _kokoro(text, out)
        if eng == "piper":
            return _piper(text, piper_model, out)
        return False

    paths: list[Path] = []
    for i, sc in enumerate(scenes):
        wav = work_dir / f"scene-{i:03d}.wav"
        done = False
        for eng in order:
            if synth_one(sc.text, wav, eng):
                used = used or eng
                done = True
                break
        if not done:
            _placeholder_wav(sc.text, wav)
            used = used or "placeholder"
            if engine == "auto":
                # one failure (e.g. no internet) → don't retry every engine for every scene
                order = []
        paths.append(wav)
    return (used or "placeholder"), paths


def _to_wav(src_mp3: Path, dst_wav: Path) -> bool:
    from .editor import ffmpeg_exe
    if src_mp3.suffix.lower() == ".wav":
        shutil.copyfile(src_mp3, dst_wav)
        return True
    r = subprocess.run([ffmpeg_exe(), "-y", "-i", str(src_mp3), "-ar", "44100", "-ac", "1", str(dst_wav)],
                       capture_output=True, timeout=120)
    return r.returncode == 0 and dst_wav.is_file()
