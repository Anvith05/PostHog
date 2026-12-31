import { NextResponse } from "next/server";

// Research gatherer: given a topic, collects INSPIRATION material only —
// past YouTube videos (titles), articles + snippets, a Wikipedia summary,
// copyright-free images (Openverse / Creative Commons), and Google search
// suggestions. Everything is fetched in parallel; any single source failing
// just yields an empty section. No API keys required anywhere.
export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export const maxDuration = 30;

const UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36";

const stripTags = (s) =>
  (s || "")
    .replace(/<[^>]*>/g, "")
    .replace(/&quot;/g, '"')
    .replace(/&#x27;/g, "'")
    .replace(/&amp;/g, "&")
    .replace(/&nbsp;/g, " ")
    .replace(/\s+/g, " ")
    .trim();

async function fetchText(url, ms = 12000) {
  const r = await fetch(url, {
    headers: { "User-Agent": UA, "Accept-Language": "en-US,en;q=0.9" },
    signal: AbortSignal.timeout(ms),
  });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return await r.text();
}

async function fetchJson(url, ms = 12000) {
  const r = await fetch(url, {
    headers: { "User-Agent": UA, Accept: "application/json" },
    signal: AbortSignal.timeout(ms),
  });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return await r.json();
}

function ddgResults(html, limit = 8) {
  const out = [];
  const snippets = [...html.matchAll(/class="result__snippet"[^>]*>([\s\S]*?)<\/a>/g)].map((x) => stripTags(x[1]));
  const re = /class="result__a" href="([^"]+)"[^>]*>([\s\S]*?)<\/a>/g;
  let m; let i = 0;
  while ((m = re.exec(html)) && out.length < limit) {
    let href = m[1];
    try {
      const u = href.startsWith("//") ? new URL("https:" + href) : new URL(href, "https://duckduckgo.com");
      const uddg = u.searchParams.get("uddg");
      if (uddg) href = uddg;
      else if (u.protocol.startsWith("http")) href = u.href;
    } catch {}
    out.push({ title: stripTags(m[2]), url: href, snippet: snippets[i] || "" });
    i++;
  }
  return out;
}

async function searchDDG(query, limit = 8) {
  const html = await fetchText(`https://html.duckduckgo.com/html/?q=${encodeURIComponent(query)}`);
  return ddgResults(html, limit);
}

export async function POST(req) {
  try {
    const { topic, lang = "en" } = await req.json().catch(() => ({}));
    const q = (topic || "").trim().slice(0, 200);
    if (!q) return NextResponse.json({ error: "Missing topic" }, { status: 400 });
    const wl = lang === "hi" ? "hi" : "en";

    const [videosR, articlesR, wikiR, imagesR, suggR] = await Promise.allSettled([
      searchDDG(`${q} site:youtube.com`, 8),
      searchDDG(q, 8),
      (async () => {
        const s = await fetchJson(`https://${wl}.wikipedia.org/w/api.php?action=query&list=search&srsearch=${encodeURIComponent(q)}&srlimit=5&format=json`);
        const hits = s?.query?.search || [];
        const top = hits[0];
        if (!top) return null;
        const e = await fetchJson(`https://${wl}.wikipedia.org/w/api.php?action=query&prop=excerpts&explaintext=1&exintro=1&titles=${encodeURIComponent(top.title)}&format=json`);
        const pages = e?.query?.pages || {};
        const page = Object.values(pages)[0];
        return {
          title: top.title,
          url: `https://${wl}.wikipedia.org/wiki/${encodeURIComponent(top.title.replace(/ /g, "_"))}`,
          extract: (page?.extract || "").replace(/\s+/g, " ").trim().slice(0, 900),
          related: hits.slice(1, 5).map((x) => x.title),
        };
      })(),
      (async () => {
        const j = await fetchJson(`https://api.openverse.org/v1/images/?q=${encodeURIComponent(q)}&page_size=10&license_type=all`);
        return (j?.results || [])
          .filter((r) => r?.url?.startsWith("http"))
          .slice(0, 10)
          .map((r) => ({
            title: r.title || "Untitled image",
            url: r.url,
            page: r.foreign_landing_url || r.url,
            license: `${r.license || ""} ${r.license_version || ""}`.trim(),
            creator: r.creator || "",
            width: r.width || 0,
            height: r.height || 0,
          }));
      })(),
      (async () => {
        const j = await fetchJson(`https://suggestqueries.google.com/complete/search?client=firefox&q=${encodeURIComponent(q)}`, 8000);
        return Array.isArray(j?.[1]) ? j[1].slice(0, 6) : [];
      })(),
    ]);

    const val = (r, fb) => (r.status === "fulfilled" ? r.value : fb);
    const videos = val(videosR, []).filter((v) => v.url.includes("youtube.com"));
    const articles = val(articlesR, []).filter((a) => !a.url.includes("youtube.com")).slice(0, 8);
    const results = [videosR, articlesR, wikiR, imagesR, suggR];

    return NextResponse.json({
      topic: q,
      videos,
      articles,
      wiki: val(wikiR, null),
      images: val(imagesR, []),
      suggestions: val(suggR, []),
      partial: results.some((r) => r.status === "rejected"),
    });
  } catch (e) {
    return NextResponse.json({ error: `Research failed: ${e?.message || e}` }, { status: 500 });
  }
}
