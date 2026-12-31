// Voice synthesis chain:
//  1. Browser-direct Edge TTS (lib/edgeTts.js) — runs from the visitor's own
//     connection with a correct Sec-MS-GEC token; best quality, bypasses
//     datacenter-IP blocks on the serverless endpoint.
//  2. Server proxy /api/tts (Edge TTS → Google TTS fallback).
// Samples additionally fall back to the device's built-in system voice so the
// Listen button always plays *something* even if the network voice is down
// (renders still require real audio bytes from steps 1–2).

import { edgeTtsSynthesize, describeErr } from "./edgeTts";

export { describeErr };

const sampleCache = new Map(); // key → objectURL

async function serverTts(text, voice) {
  const r = await fetch("/api/tts", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, voice }),
  });
  if (!r.ok) {
    let msg = `Voice server error (${r.status})`;
    try { const j = await r.json(); if (j?.error) msg = j.error; } catch {}
    throw new Error(msg);
  }
  return r.blob();
}

export async function synthesizeSpeech(text, voice) {
  const clean = (text || "").trim();
  if (!clean) throw new Error("No text to speak");
  const errors = [];
  try {
    const blob = await edgeTtsSynthesize(clean, voice, { timeoutMs: 25000, attempts: 2 });
    return { blob, engine: "browser-neural" };
  } catch (e) { errors.push(`direct: ${describeErr(e)}`); }
  try {
    const blob = await serverTts(clean, voice);
    return { blob, engine: "server-neural" };
  } catch (e) { errors.push(`server: ${describeErr(e)}`); }
  throw new Error(`Voice generation failed. ${errors.join(" · ")}`);
}

// Built-in OS voice preview (no audio file — playback only). Returns a promise
// resolving when speech ends, or null if speechSynthesis is unavailable.
export function speakWithSystemVoice(text, lang = "en") {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return null;
  try {
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = lang === "hi" ? "hi-IN" : "en-IN";
    u.rate = 1;
    u.pitch = 1;
    const voices = window.speechSynthesis.getVoices();
    const match =
      voices.find((v) => (v.lang || "").toLowerCase().startsWith(u.lang.toLowerCase())) ||
      voices.find((v) => (v.lang || "").toLowerCase().startsWith(lang));
    if (match) u.voice = match;
    const done = new Promise((res) => {
      u.onend = () => res(true);
      u.onerror = () => res(false);
      // Safety net for browsers that drop callbacks.
      setTimeout(() => res(true), Math.min(25000, 3000 + text.length * 90));
    });
    window.speechSynthesis.speak(u);
    return done;
  } catch {
    return null;
  }
}

// Cached sample playback for voice cards.
// Returns { via: "neural", audio } or { via: "system", done, error }.
export async function playVoiceSample(sampleText, voiceId, lang = "en") {
  const key = `${voiceId}::${sampleText.slice(0, 80)}`;
  let url = sampleCache.get(key);
  if (!url) {
    try {
      const { blob } = await synthesizeSpeech(sampleText, voiceId);
      url = URL.createObjectURL(blob);
      sampleCache.set(key, url);
    } catch (e) {
      const done = speakWithSystemVoice(sampleText, lang);
      if (done) return { via: "system", audio: null, url: null, done, error: e };
      throw e;
    }
  }
  const audio = new Audio(url);
  await audio.play();
  return { via: "neural", audio, url };
}
