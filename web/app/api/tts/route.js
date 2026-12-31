import { NextResponse } from "next/server";
import { edgeTtsSynthesize, describeErr } from "../../../lib/edgeTts";

// Neural text-to-speech API (fallback path — the browser now tries a direct
// connection first, see lib/voices.js). Chain: our own Edge TTS client
// (correct Sec-MS-GEC via BigInt ticks) → Google Translate TTS.
// Both free, no API key. Hard timeouts keep us inside maxDuration.
export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export const maxDuration = 60;

const VOICE_RE = /^[a-z]{2}-[A-Z]{2}-[A-Za-z]+Neural$/;

async function googleTts(text, lang) {
  const chunks = [];
  let rest = text;
  while (rest.length > 180) {
    let cut = rest.slice(0, 180);
    const lastSpace = cut.lastIndexOf(" ");
    if (lastSpace > 60) cut = cut.slice(0, lastSpace);
    chunks.push(cut);
    rest = rest.slice(cut.length).trim();
  }
  if (rest) chunks.push(rest);
  const parts = [];
  for (const c of chunks) {
    const url = `https://translate.google.com/translate_tts?ie=UTF-8&client=tw-ob&q=${encodeURIComponent(c)}&tl=${encodeURIComponent(lang)}`;
    const r = await fetch(url, {
      headers: { "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36" },
      signal: AbortSignal.timeout(10000),
    });
    if (!r.ok) throw new Error(`Google voice HTTP ${r.status}`);
    const buf = await r.arrayBuffer();
    if (buf.byteLength < 500) throw new Error("Google voice returned empty audio");
    parts.push(new Uint8Array(buf));
  }
  return new Blob(parts, { type: "audio/mpeg" });
}

export async function POST(req) {
  try {
    const { text, voice } = await req.json();
    if (!text || typeof text !== "string") return NextResponse.json({ error: "Missing text" }, { status: 400 });
    const clean = text.trim().slice(0, 2000);
    if (!clean) return NextResponse.json({ error: "Empty text" }, { status: 400 });
    const v = VOICE_RE.test(voice || "") ? voice : "en-IN-NeerjaNeural";
    const errors = [];
    try {
      const blob = await edgeTtsSynthesize(clean, v, { timeoutMs: 15000, attempts: 2 });
      return new NextResponse(await blob.arrayBuffer(), { headers: { "Content-Type": "audio/mpeg", "Cache-Control": "no-store" } });
    } catch (e) { errors.push(`Edge: ${describeErr(e)}`); }
    try {
      const blob = await googleTts(clean, v.slice(0, 2));
      return new NextResponse(await blob.arrayBuffer(), { headers: { "Content-Type": "audio/mpeg", "Cache-Control": "no-store", "X-Voice-Fallback": "google" } });
    } catch (e) { errors.push(`Google: ${describeErr(e)}`); }
    return NextResponse.json({ error: `Voice services unavailable right now. ${errors.join(" · ")}` }, { status: 502 });
  } catch (e) {
    return NextResponse.json({ error: `Voice request failed: ${describeErr(e)}` }, { status: 500 });
  }
}
