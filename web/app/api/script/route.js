import { NextResponse } from "next/server";

// Optional AI draft via OpenRouter free models (server-side key only).
// Without a key the browser generates its editable draft locally (lib/script.js).
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const SYSTEM = `You are a YouTube scriptwriter for a faceless educational channel.
Write an ORIGINAL script. Scene 1: a specific curiosity hook (no "hey guys welcome back").
Middle scenes: one clear idea each, concrete example, an open loop to hold attention, a new visual angle every scene.
Final scene: payoff + one useful takeaway + soft subscribe CTA.
Spoken style, short sentences, no clickbait lies, no guaranteed-money or medical-cure claims.
Return ONLY JSON: {"title":"...","scenes":[{"text":"...","headline":"3-6 words","query":"stock search phrase","chapter":""}]}`;

export async function POST(req) {
  const key = process.env.OPENROUTER_API_KEY || "";
  if (!key) return NextResponse.json({ provider: "local-draft", script: null });
  try {
    const { topic, niche, mode, lang } = await req.json();
    const model = process.env.OPENROUTER_MODEL || "meta-llama/llama-3.3-70b-instruct:free";
    const target = mode === "shorts" ? "~110-140 words, 5-7 scenes, under 60 seconds" : mode === "epic" ? "~1300-1500 words, 16-22 scenes, 9-11 minutes" : "~320-420 words, 7-10 scenes, 2-3 minutes";
    const langNote = lang === "hi" ? "\nWrite the ENTIRE script in Hindi (Devanagari script), spoken style. Headlines also in Hindi." : "";
    const r = await fetch("https://openrouter.ai/api/v1/chat/completions", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${key}` },
      body: JSON.stringify({
        model, temperature: 0.8,
        messages: [
          { role: "system", content: SYSTEM },
          { role: "user", content: `Topic: ${topic}\nNiche: ${niche}\nLength: ${target}. Each scene text = 1-3 spoken sentences.${langNote}` },
        ],
      }),
    });
    if (!r.ok) throw new Error(`OpenRouter ${r.status}`);
    const d = await r.json();
    const raw = d?.choices?.[0]?.message?.content || "";
    const m = raw.match(/\{[\s\S]*\}/);
    if (!m) throw new Error("Bad AI response");
    const parsed = JSON.parse(m[0]);
    const scenes = (parsed.scenes || []).filter((s) => s.text?.trim()).map((s) => ({
      text: String(s.text).trim(), headline: String(s.headline || s.text.slice(0, 40)).trim(),
      query: String(s.query || topic).trim(), chapter: String(s.chapter || ""),
    }));
    if (!scenes.length) throw new Error("No scenes returned");
    return NextResponse.json({ provider: "openrouter", script: { title: String(parsed.title || topic), scenes } });
  } catch (e) {
    return NextResponse.json({ provider: "local-draft", script: null, note: String(e?.message || e).slice(0, 120) });
  }
}
