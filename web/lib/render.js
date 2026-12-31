// Browser video renderer: neural voice (via /api/tts) + canvas scenes +
// FFmpeg.wasm assembly. Rendering in the browser is what makes this deployable
// on Vercel (serverless functions can't run ffmpeg for minutes) — and the MP4
// is assembled locally before any upload to the library.
import { sceneImageBlob, captionPng } from "./scenes";

const CORE = "https://cdn.jsdelivr.net/npm/@ffmpeg/core@0.12.10/dist/esm";
let ffmpegPromise = null;

async function loadFfmpeg(onProgress) {
  if (!ffmpegPromise) {
    ffmpegPromise = (async () => {
      const [{ FFmpeg }, { toBlobURL }] = await Promise.all([import("@ffmpeg/ffmpeg"), import("@ffmpeg/util")]);
      const ff = new FFmpeg();
      ff.on("log", () => {});
      await ff.load({
        coreURL: await toBlobURL(`${CORE}/ffmpeg-core.js`, "text/javascript"),
        wasmURL: await toBlobURL(`${CORE}/ffmpeg-core.wasm`, "application/wasm"),
        workerURL: await toBlobURL(`${CORE}/ffmpeg-core.worker.js`, "text/javascript"),
      });
      return ff;
    })();
  }
  const ff = await ffmpegPromise;
  ff.on("progress", ({ progress }) => onProgress?.(Math.round(Math.max(0, Math.min(1, progress)) * 100)));
  return ff;
}

function chunkText(text, maxWords = 7) {
  const words = (text || "").split(/\s+/).filter(Boolean); const out = [];
  for (let i = 0; i < words.length; i += maxWords) out.push(words.slice(i, i + maxWords).join(" "));
  return out.length ? out : [text || ""];
}

async function audioDuration(blob) {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(blob);
    const a = new Audio();
    a.preload = "metadata";
    a.onloadedmetadata = () => { const d = a.duration || 0; URL.revokeObjectURL(url); resolve(d); };
    a.onerror = () => { URL.revokeObjectURL(url); resolve(0); };
    a.src = url;
  });
}

async function fetchVoice(text, voice) {
  const r = await fetch("/api/tts", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, voice }),
  });
  if (!r.ok) {
    let msg = `Voice service error (${r.status})`;
    try { msg = (await r.json()).error || msg; } catch {}
    throw new Error(msg);
  }
  return r.blob();
}

/**
 * Render MP4 in the browser.
 * opts: { scenes, voice, size:[W,H], palette, accent, onStage(stage, detail, progress01) }
 * returns { blob, durations }
 */
export async function renderVideo({ scenes, voice, size, palette, accent, onStage }) {
  const [W, H] = size;
  const fps = 24;
  onStage?.("engine", "Loading the in-browser video engine (FFmpeg.wasm)…", 0.02);
  const [{ fetchFile }, ff] = await Promise.all([import("@ffmpeg/util"), loadFfmpeg((p) => onStage?.("edit", `Editing video… ${p}%`, 0.35 + p / 100 * 0.6))]);

  const durations = [];
  const segNames = [];
  for (let i = 0; i < scenes.length; i++) {
    const sc = scenes[i];
    onStage?.("voice", `Voiceover scene ${i + 1}/${scenes.length} (neural voice)…`, 0.05 + (i / scenes.length) * 0.15);
    const voiceBlob = await fetchVoice(sc.text, voice);
    let dur = await audioDuration(voiceBlob);
    if (!dur || !isFinite(dur)) dur = Math.max(2, (sc.text || "").split(/\s+/).length / 2.6);
    durations.push(dur);

    onStage?.("edit", `Editing scene ${i + 1}/${scenes.length}…`, 0.25 + (i / scenes.length) * 0.55);
    const imgBlob = await sceneImageBlob(sc, i, W, H, palette, accent);
    await ff.writeFile(`img${i}.png`, await fetchFile(imgBlob));
    await ff.writeFile(`voice${i}.mp3`, await fetchFile(voiceBlob));

    const chunks = chunkText(sc.text);
    const weights = chunks.map((c) => c.split(" ").length);
    const total = weights.reduce((a, b) => a + b, 0) || 1;
    const frames = Math.max(fps, Math.round(dur * fps));
    const zoom = i % 2 === 0 ? `min(1+0.0006*on,1.12)` : `max(1.12-0.0006*on,1.0)`;
    let fc = `[0:v]scale=${W}:${H},zoompan=z='${zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=${frames}:s=${W}x${H}:fps=${fps},setsar=1,format=yuv420p[v0]`;
    let cur = "v0"; let t = 0;
    const args = ["-y", "-loop", "1", "-framerate", String(fps), "-i", `img${i}.png`];
    for (let k = 0; k < chunks.length; k++) {
      const span = (dur * weights[k]) / total;
      const capBlob = await captionPng(chunks[k], W);
      await ff.writeFile(`cap${i}-${k}.png`, await fetchFile(capBlob));
      args.push("-loop", "1", "-framerate", String(fps), "-i", `cap${i}-${k}.png`);
      const out = `v${k + 1}`;
      fc += `;[${cur}][${k + 1}:v]overlay=0:${H - 170}:enable='between(t,${t.toFixed(2)},${(t + span).toFixed(2)})'[${out}]`;
      cur = out; t += span;
    }
    const audioIdx = chunks.length + 1;
    args.push("-i", `voice${i}.mp3`);
    args.push("-filter_complex", fc, "-map", `[${cur}]`, "-map", `${audioIdx}:a`,
      "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26", "-pix_fmt", "yuv420p",
      "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-t", dur.toFixed(2), "-shortest", `seg${i}.mp4`);
    const rc = await ff.exec(args);
    if (rc !== 0) throw new Error(`Video editing failed at scene ${i + 1}. Try Fast 480p quality.`);
    segNames.push(`seg${i}.mp4`);
  }

  onStage?.("edit", "Joining scenes…", 0.92);
  await ff.writeFile("concat.txt", segNames.map((s) => `file '${s}'`).join("\n"));
  await ff.exec(["-y", "-f", "concat", "-safe", "0", "-i", "concat.txt", "-c", "copy", "joined.mp4"]);
  onStage?.("final", "Finalizing MP4 (48kHz audio, fast-start)…", 0.97);
  const rc = await ff.exec(["-y", "-i", "joined.mp4", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", "final.mp4"]);
  if (rc !== 0) throw new Error("Finalizing the video failed. Try Fast 480p quality or a shorter script.");
  const data = await ff.readFile("final.mp4");
  const blob = new Blob([data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength)], { type: "video/mp4" });
  onStage?.("done", "Done — your MP4 is ready to download.", 1);
  return { blob, durations };
}
