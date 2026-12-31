import { NextResponse } from "next/server";

// Image proxy so canvas/render code can use copyright-free photos picked in
// Research without CORS tainting. Basic SSRF guard + size/type limits.
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const PRIVATE = /^(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|0\.|::1|\[::1\])/i;

export async function GET(req) {
  try {
    const url = new URL(req.url).searchParams.get("url") || "";
    let u;
    try { u = new URL(url); } catch { return NextResponse.json({ error: "Bad url" }, { status: 400 }); }
    if (u.protocol !== "https:" && u.protocol !== "http:") return NextResponse.json({ error: "Only http(s) images" }, { status: 400 });
    if (PRIVATE.test(u.hostname)) return NextResponse.json({ error: "Blocked host" }, { status: 400 });
    const r = await fetch(u.href, {
      headers: { "User-Agent": "Mozilla/5.0 yt-autopilot/1.0" },
      signal: AbortSignal.timeout(10000),
      redirect: "follow",
    });
    if (!r.ok) return NextResponse.json({ error: `Image fetch failed (${r.status})` }, { status: 502 });
    const ct = r.headers.get("content-type") || "";
    if (!ct.startsWith("image/")) return NextResponse.json({ error: "Not an image" }, { status: 415 });
    const buf = await r.arrayBuffer();
    if (buf.byteLength > 6 * 1024 * 1024) return NextResponse.json({ error: "Image too large (max 6MB)" }, { status: 413 });
    return new NextResponse(buf, { headers: { "Content-Type": ct, "Cache-Control": "public, max-age=86400" } });
  } catch (e) {
    return NextResponse.json({ error: `Image proxy failed: ${e?.message || e}` }, { status: 502 });
  }
}
