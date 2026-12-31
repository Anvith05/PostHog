// Minimal Microsoft Edge neural-TTS client (browser + Node >= 22, no deps).
//
// Why hand-rolled: Microsoft now requires a Sec-MS-GEC token on the
// readaloud WebSocket. The older npm wrappers either omit it entirely
// (connection dropped instantly → "Connection Error") or compute the
// tick count with float64 math, which loses integer precision at
// ~1.3e17 ticks and produces wrong hashes (intermittent 403s).
// Here the ticks are computed with BigInt (exact) and SHA-256 via
// WebCrypto, which exists in browsers and modern Node alike.

const CLIENT_TOKEN = "6A5AA1D4EAFF4E9FB37E23D68491D6F4";
const GEC_VERSION = "1-130.0.2849.68";
const SYNTH_URL = `wss://speech.platform.bing.com/consumer/speech/synthesize/readaloud/edge/v1?TrustedClientToken=${CLIENT_TOKEN}`;

export function describeErr(e) {
  if (!e) return "Unknown error";
  if (e instanceof Error) return e.message;
  if (typeof e === "string") return e;
  if (typeof e === "object") {
    if (typeof e.message === "string" && e.message) return e.message;
    if ("code" in e) return `Connection closed (code ${e.code})`;
    if (e.type) return `Connection error (${e.type})`;
  }
  return String(e);
}

function uuidHex() {
  const c = globalThis.crypto;
  if (c?.randomUUID) return c.randomUUID().replace(/-/g, "");
  const b = new Uint8Array(16);
  c.getRandomValues(b);
  return [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
}

async function secMsGec() {
  // Windows FILETIME ticks (100ns since 1601), rounded down to 5-minute
  // windows, SHA-256 of "<ticks><trusted token>", uppercase hex.
  const ticks = (BigInt(Math.floor(Date.now() / 1000)) + 11644473600n) * 10000000n;
  const rounded = ticks - (ticks % 3000000000n);
  const digest = await globalThis.crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(`${rounded}${CLIENT_TOKEN}`)
  );
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("").toUpperCase();
}

const xmlEscape = (s) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&apos;");

function parseHeaders(text) {
  const headers = {};
  for (const line of text.split("\r\n")) {
    const i = line.indexOf(":");
    if (i > 0) headers[line.slice(0, i).trim()] = line.slice(i + 1).trim();
  }
  return headers;
}

async function synthOnce(text, voice, timeoutMs) {
  const gec = await secMsGec();
  const url = `${SYNTH_URL}&ConnectionId=${uuidHex()}&Sec-MS-GEC=${gec}&Sec-MS-GEC-Version=${GEC_VERSION}`;
  const locale = voice.split("-").slice(0, 2).join("-") || "en-US";
  // Sentence pauses + emoji stripping make neural voices sound human.
  const cleanText = text.replace(/[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\uFE0F]/gu, "").replace(/\s+/g, " ").trim();
  const sentences = cleanText.split(/(?<=[.!?।])\s+/).filter(Boolean);
  const inner = (sentences.length ? sentences : [cleanText]).map(xmlEscape).join("<break time='300ms'/>");
  const ssml = `<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='${locale}'><voice name='${voice}'><prosody pitch='+0Hz' rate='+0%' volume='+0%'>${inner}</prosody></voice></speak>`;
  const configBody = JSON.stringify({
    context: { synthesis: { audio: { metadataoptions: { sentenceBoundaryEnabled: "false", wordBoundaryEnabled: "false" }, outputFormat: "audio-24khz-48kbitrate-mono-mp3" } } },
  });

  return await new Promise((resolve, reject) => {
    const chunks = [];
    let settled = false;
    let ws = null;
    const finish = (fn, val) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      try { ws?.close(); } catch {}
      fn(val);
    };
    const timer = setTimeout(
      () => finish(reject, new Error(`Voice connection timed out after ${Math.round(timeoutMs / 1000)}s (${chunks.length} audio chunks received)`)),
      timeoutMs
    );
    try {
      ws = new WebSocket(url);
    } catch (e) {
      finish(reject, new Error(`Could not open voice connection: ${describeErr(e)}`));
      return;
    }
    ws.binaryType = "arraybuffer";
    ws.onopen = () => {
      ws.send(`X-RequestId:${uuidHex()}\r\nContent-Type:application/json; charset=utf-8\r\nPath:speech.config\r\n\r\n${configBody}`);
      ws.send(`X-RequestId:${uuidHex()}\r\nContent-Type:application/ssml+xml\r\nX-Timestamp:${new Date().toISOString()}\r\nPath:ssml\r\n\r\n${ssml}`);
    };
    ws.onmessage = (ev) => {
      try {
        if (ev.data instanceof ArrayBuffer) {
          const bytes = new Uint8Array(ev.data);
          if (bytes.length < 2) return;
          const hlen = (bytes[0] << 8) | bytes[1];
          // Binary frames: [uint16 header length][headers][audio bytes]
          const audio = bytes.subarray(2 + hlen);
          if (audio.length) chunks.push(audio.slice());
        } else if (typeof ev.data === "string") {
          const splitAt = ev.data.indexOf("\r\n\r\n");
          const headers = parseHeaders(splitAt >= 0 ? ev.data.slice(0, splitAt) : ev.data);
          if (headers.Path === "turn.end") {
            const total = chunks.reduce((n, c) => n + c.length, 0);
            if (total > 500) finish(resolve, new Blob(chunks, { type: "audio/mpeg" }));
            else finish(reject, new Error(`Voice service returned no audio (${total} bytes)`));
          }
        }
      } catch (e) {
        finish(reject, new Error(`Voice stream error: ${describeErr(e)}`));
      }
    };
    // onerror carries no useful detail in browsers; onclose (or the timeout) settles.
    ws.onerror = () => {};
    ws.onclose = (ev) => {
      if (settled) return;
      const total = chunks.reduce((n, c) => n + c.length, 0);
      const code = ev?.code ?? "?";
      finish(reject, new Error(
        total > 500
          ? `Voice connection closed early (code ${code}) after ${total} bytes`
          : `Voice connection closed immediately (code ${code}) — service unreachable or rejected the connection`
      ));
    };
  });
}

export async function edgeTtsSynthesize(text, voice, { timeoutMs = 30000, attempts = 2 } = {}) {
  const clean = (text || "").trim();
  if (!clean) throw new Error("No text to speak");
  let lastErr = null;
  for (let a = 1; a <= attempts; a++) {
    try {
      return await synthOnce(clean, voice, timeoutMs);
    } catch (e) {
      lastErr = e;
      if (a < attempts) await new Promise((r) => setTimeout(r, 600));
    }
  }
  throw lastErr instanceof Error ? lastErr : new Error(describeErr(lastErr));
}
