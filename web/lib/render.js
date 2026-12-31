// Browser video renderer — hardened after a reported "render failed":
//  Voices: browser-direct neural TTS → server proxy (lib/voices.js), fetched
//          ONCE up front so fallbacks never re-pay that cost.
//  Editing: FFmpeg.wasm loaded from CDN ESM (bypasses bundler worker issues),
//           falling back to the bundled npm build; core from jsDelivr → unpkg.
//  Last resort: realtime Canvas+MediaRecorder renderer (always produces a file).
import { sceneImageBlob, captionPng, drawCaption, drawScene } from "./scenes";
import { synthesizeSpeech, describeErr } from "./voices";

const CORE_BASES = [
  "https://cdn.jsdelivr.net/npm/@ffmpeg/core@0.12.10/dist/esm",
  "https://unpkg.com/@ffmpeg/core@0.12.10/dist/esm",
];
const FFMPEG_ESM = "https://cdn.jsdelivr.net/npm/@ffmpeg/ffmpeg@0.12.15/dist/esm/index.js";

function chunkText(text, maxWords = 7) {
  const words = (text || "").split(/\s+/).filter(Boolean); const out = [];
  for (let i = 0; i < words.length; i += maxWords) out.push(words.slice(i, i + maxWords).join(" "));
  return out.length ? out : [text || ""];
}

async function toUint8(input) {
  if (input instanceof Blob) return new Uint8Array(await input.arrayBuffer());
  if (input instanceof ArrayBuffer) return new Uint8Array(input);
  if (input instanceof Uint8Array) return input;
  const r = await fetch(input); return new Uint8Array(await r.arrayBuffer());
}
async function toBlobUrl(url, type) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`CDN ${r.status} for ${url.split("/").pop()}`);
  return URL.createObjectURL(new Blob([await r.blob()], { type }));
}

async function loadFfmpeg(onStage) {
  let FFmpegCtor = null; let loadErr = null;
  try {
    const mod = await import(/* webpackIgnore: true */ FFMPEG_ESM);
    FFmpegCtor = mod.FFmpeg;
  } catch (e) { loadErr = e; }
  if (!FFmpegCtor) {
    try { ({ FFmpeg: FFmpegCtor } = await import("@ffmpeg/ffmpeg")); }
    catch (e2) { throw new Error(`Video engine failed to load (CDN: ${loadErr?.message || loadErr}; bundled: ${e2?.message || e2}). Check your internet connection and retry.`); }
  }
  const errors = [];
  for (const base of CORE_BASES) {
    try {
      onStage?.("engine", `Loading video engine from CDN…`, 0.04);
      const ff = new FFmpegCtor();
      await ff.load({
        coreURL: await toBlobUrl(`${base}/ffmpeg-core.js`, "text/javascript"),
        wasmURL: await toBlobUrl(`${base}/ffmpeg-core.wasm`, "application/wasm"),
        workerURL: await toBlobUrl(`${base}/ffmpeg-core.worker.js`, "text/javascript"),
      });
      return ff;
    } catch (e) { errors.push(`${base.includes("jsdelivr") ? "jsDelivr" : "unpkg"}: ${e?.message || e}`); }
  }
  throw new Error(`Video engine failed to load from both CDNs (${errors.join("; ")}). Check internet/VPN and retry.`);
}

function audioDuration(blob) {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(blob); const a = new Audio();
    a.preload = "metadata";
    a.onloadedmetadata = () => { const d = a.duration || 0; URL.revokeObjectURL(url); resolve(d); };
    a.onerror = () => { URL.revokeObjectURL(url); resolve(0); };
    a.src = url;
  });
}

async function renderWithFfmpeg({ scenes, voiceBlobs, durations, size, palette, accent, onStage }) {
  const [W, H] = size; const fps = 24;
  const ff = await loadFfmpeg(onStage);
  ff.on("progress", ({ progress }) => onStage?.("edit", `Editing video… ${Math.round(Math.max(0, Math.min(1, progress)) * 100)}%`, 0.35 + (Math.max(0, Math.min(1, progress)) * 0.55)));
  const segNames = [];
  for (let i = 0; i < scenes.length; i++) {
    const sc = scenes[i]; const dur = durations[i];
    onStage?.("edit", `Editing scene ${i + 1}/${scenes.length}…`, 0.3 + (i / scenes.length) * 0.55);
    const imgBlob = await sceneImageBlob(sc, i, W, H, palette, accent);
    await ff.writeFile(`img${i}.png`, await toUint8(imgBlob));
    await ff.writeFile(`voice${i}.mp3`, await toUint8(voiceBlobs[i]));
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
      await ff.writeFile(`cap${i}-${k}.png`, await toUint8(capBlob));
      args.push("-loop", "1", "-framerate", String(fps), "-i", `cap${i}-${k}.png`);
      const out = `v${k + 1}`;
      fc += `;[${cur}][${k + 1}:v]overlay=0:${H - 170}:enable='between(t,${t.toFixed(2)},${(t + span).toFixed(2)})'[${out}]`;
      cur = out; t += span;
    }
    args.push("-i", `voice${i}.mp3`, "-filter_complex", fc, "-map", `[${cur}]`, "-map", `${chunks.length + 1}:a`,
      "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26", "-pix_fmt", "yuv420p",
      "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-t", dur.toFixed(2), "-shortest", `seg${i}.mp4`);
    const rc = await ff.exec(args);
    if (rc !== 0) throw new Error(`Editing failed at scene ${i + 1} (ffmpeg exit ${rc}). Try Fast 480p or shorter scenes.`);
    segNames.push(`seg${i}.mp4`);
  }
  onStage?.("final", "Joining scenes and finalizing MP4…", 0.93);
  await ff.writeFile("concat.txt", segNames.map((s) => `file '${s}'`).join("\n"));
  let rc = await ff.exec(["-y", "-f", "concat", "-safe", "0", "-i", "concat.txt", "-c", "copy", "joined.mp4"]);
  if (rc !== 0) throw new Error(`Joining scenes failed (exit ${rc}).`);
  rc = await ff.exec(["-y", "-i", "joined.mp4", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", "final.mp4"]);
  if (rc !== 0) throw new Error(`Finalizing failed (exit ${rc}).`);
  const data = await ff.readFile("final.mp4");
  const bytes = data instanceof Uint8Array ? data : new Uint8Array(data);
  return { blob: new Blob([bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength)], { type: "video/mp4" }), ext: "mp4", engine: "ffmpeg-wasm" };
}

// ── Fallback: realtime Canvas + MediaRecorder (produces MP4 where supported, else WebM) ──
async function renderViaRecorder({ scenes, voiceBlobs, durations, size, palette, accent, onStage }) {
  const [W, H] = size;
  const canvas = document.createElement("canvas"); canvas.width = W; canvas.height = H;
  const ctx = canvas.getContext("2d");
  const stream = canvas.captureStream(30);
  const AC = window.AudioContext || window.webkitAudioContext;
  const actx = new AC();
  const audioDest = actx.createMediaStreamDestination();
  const gain = actx.createGain(); gain.gain.value = 1;
  gain.connect(audioDest); gain.connect(actx.destination);
  [...stream.getAudioTracks()].forEach(() => {});
  const combined = new MediaStream([...stream.getVideoTracks(), ...audioDest.stream.getAudioTracks()]);
  const mime = ["video/mp4;codecs=avc1.42E01E,mp4a.40.2", "video/mp4", "video/webm;codecs=vp9,opus", "video/webm"]
    .find((m) => window.MediaRecorder && MediaRecorder.isTypeSupported(m));
  if (!mime) throw new Error("No supported video recorder in this browser. Please try Chrome/Edge.");
  const rec = new MediaRecorder(combined, { mimeType: mime, videoBitsPerSecond: 2_500_000 });
  const parts = [];
  rec.ondataavailable = (e) => { if (e.data.size) parts.push(e.data); };
  const done = new Promise((res, rej) => { rec.onstop = res; rec.onerror = (e) => rej(e.error || new Error("Recorder error")); });

  // Pre-decode scene bitmaps + audios
  const bitmaps = []; const buffers = [];
  for (let i = 0; i < scenes.length; i++) {
    onStage?.("edit", `Backup renderer: preparing scene ${i + 1}/${scenes.length}…`, 0.3 + (i / scenes.length) * 0.2);
    const imgBlob = await sceneImageBlob(scenes[i], i, W, H, palette, accent);
    bitmaps.push(await createImageBitmap(imgBlob));
    buffers.push(await actx.decodeAudioData(await voiceBlobs[i].arrayBuffer()));
  }

  rec.start(250);
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  for (let i = 0; i < scenes.length; i++) {
    const dur = durations[i];
    const chunks = chunkText(scenes[i].text);
    const weights = chunks.map((c) => c.split(" ").length);
    const total = weights.reduce((a, b) => a + b, 0) || 1;
    const src = actx.createBufferSource(); src.buffer = buffers[i]; src.connect(gain); src.start();
    const t0 = performance.now();
    await new Promise((resolve) => {
      const tick = () => {
        const el = (performance.now() - t0) / 1000;
        if (el >= dur) { resolve(); return; }
        const zoom = i % 2 === 0 ? 1 + (el / dur) * 0.12 : 1.12 - (el / dur) * 0.12;
        const sw = W / zoom, sh = H / zoom;
        ctx.drawImage(bitmaps[i], (W - sw) / 2, (H - sh) / 2, sw, sh, 0, 0, W, H);
        let acc = 0; let ci = chunks.length - 1;
        for (let k = 0; k < chunks.length; k++) { acc += (dur * weights[k]) / total; if (el < acc) { ci = k; break; } }
        drawCaption(ctx, chunks[ci], W, H);
        onStage?.("edit", `Backup renderer recording scene ${i + 1}/${scenes.length} (realtime)…`, 0.5 + (i / scenes.length) * 0.45);
        requestAnimationFrame(tick);
      };
      tick();
    });
    await wait(120);
  }
  rec.stop(); await done;
  try { actx.close(); } catch {}
  return { blob: new Blob(parts, { type: mime.split(";")[0] }), ext: mime.includes("mp4") ? "mp4" : "webm", engine: "browser-recorder-fallback" };
}

async function mapPool(items, limit, fn) {
  const results = new Array(items.length);
  let next = 0;
  async function worker() {
    while (next < items.length) {
      const idx = next++;
      results[idx] = await fn(items[idx], idx);
    }
  }
  await Promise.all(Array.from({ length: Math.min(limit, items.length) }, worker));
  return results;
}

export async function renderVideo({ scenes, voice, size, palette, accent, onStage }) {
  // 1) Voices first (once), fetched 3-at-a-time, with per-scene errors
  const engines = new Set();
  let completed = 0;
  const sungAll = await mapPool(scenes, 3, async (sc, i) => {
    onStage?.("voice", `Voiceover scene ${i + 1}/${scenes.length}…`, 0.03 + (completed / scenes.length) * 0.17);
    try {
      const sung = await synthesizeSpeech(sc.text, voice);
      engines.add(sung.engine);
      completed++;
      return sung;
    } catch (e) {
      throw new Error(`Voice failed at scene ${i + 1}: ${describeErr(e)}`);
    }
  });
  const voiceBlobs = []; const durations = [];
  for (let i = 0; i < scenes.length; i++) {
    voiceBlobs.push(sungAll[i].blob);
    let d = await audioDuration(sungAll[i].blob);
    if (!d || !isFinite(d)) d = Math.max(2, (scenes[i].text || "").split(/\s+/).length / 2.6);
    durations.push(d);
  }
  // 2) FFmpeg.wasm, 3) recorder fallback, both reusing the voice blobs
  try {
    const out = await renderWithFfmpeg({ scenes, voiceBlobs, durations, size, palette, accent, onStage });
    return { ...out, durations, voiceEngine: [...engines].join("+") };
  } catch (e) {
    onStage?.("edit", `Main editor unavailable (${String(e?.message || e).slice(0, 140)}) — switching to backup renderer…`, 0.32);
    const out = await renderViaRecorder({ scenes, voiceBlobs, durations, size, palette, accent, onStage });
    return { ...out, durations, voiceEngine: [...engines].join("+"), fallbackNote: `Main editor failed (${String(e?.message || e).slice(0, 160)}), backup renderer used.` };
  }
}
