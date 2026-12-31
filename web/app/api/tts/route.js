import { NextResponse } from "next/server";

// Neural text-to-speech, server-side (Edge TTS needs a WebSocket to Microsoft —
// browsers can't do it directly, and Vercel functions CAN for a few seconds/scene).
// Fallback: Google Translate TTS audio chunks. Both are free, no API key.
export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export const maxDuration = 60;

const VOICE_RE = /^[a-z]{2}-[A-Z]{2}-[A-Za-z]+Neural$/;

async function edgeTts(text, voice) {
  const { generateSpeech } = await import("@bestcodes/edge-tts");
  const audio = await generateSpeech({ text, voice });
  const buf = Buffer.isBuffer(audio) ? audio : Buffer.from(audio);
  if (!buf || buf.length < 800) throw new Error("Empty audio from voice service");
  return buf;
}

async function googleTts(text, lang) {
  const chunks = [];
  let rest = text;
  while (rest.length > 180) {
    let cut = rest.slice(0, 180);
    const lastSpace = cut.lastIndexOf(" ");
    if (lastSpace > 60) cut = cut.slice(0, lastSpace);
    chunks.push(cut); rest = rest.slice(cut.length).trim();
  }
  if (rest) chunks.push(rest);
  const parts = [];
  for (const c of chunks) {
    const url = `https://translate.google.com/translate_tts?ie=UTF-8&client=tw-ob&q=${encodeURIComponent(c)}&tl=${encodeURIComponent(lang)}`;
    const r = await fetch(url, { headers: { "User-Agent": "Mozilla/5.0" } });
    if (!r.ok) throw new Error(`Fallback voice failed (${r.status})`);
    parts.push(Buffer.from(await r.arrayBuffer()));
  }
  return Buffer.concat(parts);
}

export async function POST(req) {
  try {
    const { text, voice } = await req.json();
    if (!text || typeof text !== "string") return NextResponse.json({ error: "Missing text" }, { status: 400 });
    const clean = text.trim().slice(0, 2000);
    if (!clean) return NextResponse.json({ error: "Empty text" }, { status: 400 });
    const v = VOICE_RE.test(voice || "") ? voice : "en-IN-NeerjaNeural";
    let lastErr = null;
    for (let attempt = 1; attempt <= 2; attempt++) {
      try {
        const buf = await edgeTts(clean, v);
        return new NextResponse(buf, { headers: { "Content-Type": "audio/mpeg", "Cache-Control": "no-store" } });
      } catch (e) { lastErr = e; }
    }
    const e1 = lastErr;
    {
      try {
        const buf = await googleTts(clean, v.slice(0, 2) === "en" ? "en" : v.slice(0, 2));
        return new NextResponse(buf, { headers: { "Content-Type": "audio/mpeg", "Cache-Control": "no-store", "X-Voice-Fallback": "google" } });
      } catch (e2) {
        return NextResponse.json({ error: `Voice service unavailable right now (${String(e1?.message || e1).slice(0, 120)}). Please retry in a moment.` }, { status: 502 });
      }
    }
  } catch (e) {
    return NextResponse.json({ error: "Voice request failed" }, { status: 500 });
  }
}
