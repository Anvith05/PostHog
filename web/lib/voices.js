// Voice synthesis chain (browser-first):
//  1. Browser-direct Edge TTS (edge-tts-client → wss://speech.platform.bing.com)
//     — runs from the visitor's own connection, bypassing datacenter-IP blocks
//       that can hit serverless functions. Best quality, same neural voices.
//  2. Server proxy /api/tts (Edge TTS on Vercel → Google TTS fallback)
// Returns { blob, engine } so the UI can tell the user which path worked.

const sampleCache = new Map(); // key → objectURL

async function browserEdgeTts(text, voice) {
  const { EdgeTTSClient, ProsodyOptions, OUTPUT_FORMAT } = await import("edge-tts-client");
  const client = new EdgeTTSClient();
  try {
    await client.setMetadata(voice, OUTPUT_FORMAT.AUDIO_24KHZ_48KBITRATE_MONO_MP3);
    const chunks = [];
    const stream = client.toStream(text, new ProsodyOptions());
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error("Browser voice timed out after 45s")), 45000);
      stream.on("data", (chunk) => {
        if (chunk && chunk.byteLength !== undefined) chunks.push(new Uint8Array(chunk));
        else if (chunk) chunks.push(chunk);
      });
      stream.on("error", (e) => { clearTimeout(timer); reject(e instanceof Error ? e : new Error(String(e || "Browser voice error"))); });
      stream.on("end", () => { clearTimeout(timer); resolve(); });
      // some builds emit 'close' instead of 'end'
      if (stream.on) stream.on("close", () => { clearTimeout(timer); resolve(); });
    });
    const total = chunks.reduce((n, c) => n + (c.byteLength || c.length || 0), 0);
    if (total < 800) throw new Error("Browser voice returned empty audio");
    return new Blob(chunks, { type: "audio/mpeg" });
  } finally {
    try { client.close(); } catch {}
  }
}

async function serverTts(text, voice) {
  const r = await fetch("/api/tts", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, voice }),
  });
  if (!r.ok) {
    let msg = `Voice server error (${r.status})`;
    try { msg = (await r.json()).error || msg; } catch {}
    throw new Error(msg);
  }
  return r.blob();
}

export async function synthesizeSpeech(text, voice) {
  const clean = (text || "").trim();
  if (!clean) throw new Error("No text to speak");
  const errors = [];
  try {
    const blob = await browserEdgeTts(clean, voice);
    return { blob, engine: "browser-neural" };
  } catch (e) { errors.push(`direct: ${e?.message || e}`); }
  try {
    const blob = await serverTts(clean, voice);
    return { blob, engine: "server-neural" };
  } catch (e) { errors.push(`server: ${e?.message || e}`); }
  throw new Error(`Voice generation failed. ${errors.join(" · ")}`);
}

// Cached sample playback for voice cards. Returns { url, audio } so the UI
// can stop/restart playback.
export async function playVoiceSample(sampleText, voice) {
  const key = `${voice}::${sampleText.slice(0, 80)}`;
  let url = sampleCache.get(key);
  if (!url) {
    const { blob } = await synthesizeSpeech(sampleText, voice);
    url = URL.createObjectURL(blob);
    sampleCache.set(key, url);
  }
  const audio = new Audio(url);
  await audio.play();
  return { url, audio };
}
