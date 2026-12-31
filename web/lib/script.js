// Script draft generator (browser port of the Python template writer in
// src/yt_autopilot/script_generator.py) + lightweight compliance checks.
// Drafts are intentionally editable — in the UI every scene can be rewritten
// before rendering, which is what makes the video *yours* for YouTube review.

function hashStr(s) {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
  return h >>> 0;
}
function seededRand(seed) {
  let a = seed || 1;
  return () => { a |= 0; a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

const HOOKS = [
  "Most people get {t} wrong in exactly the same way — and fixing that one misunderstanding changes everything downstream.",
  "Here's what nobody tells you about {t}: the obvious explanation is the least useful part.",
  "What if {t} is actually simpler than it looks — once you see the one mechanism underneath it?",
  "Think about {t} for a second. The version in your head is probably missing the piece that matters most.",
];
const POINTS = [
  ["Start with the mechanism, not the label", "Strip away the jargon first. {T} becomes clear when you ask one plain question: what is actually happening, step by step, in order? Once you can tell that story without any technical words, you understand it."],
  ["Why the obvious answer misleads", "The obvious answer feels right because it's familiar, not because it's complete. With {t}, the shortcut hides the trade-off — and the trade-off is where all the real decisions live."],
  ["A concrete example you can check", "Take a tiny, everyday example and walk it through slowly. If your explanation of {t} can't survive contact with one specific example, it's a slogan, not an explanation."],
  ["The mistake almost everyone makes", "The common error with {t} is treating it as one thing instead of a chain. Break the chain into links, check each link, and the mystery disappears — each link is ordinary on its own."],
  ["The constraint that decides the outcome", "Every good explanation of {t} ends at the same place: one constraint that limits everything else. Find yours, respect it in your decisions, and you stop fighting the system and start using it."],
  ["What changes when you apply this", "So the practical move is small and specific: apply the mechanism, not the label. Explain {t} to yourself in one sentence, test it against one example, and you'll remember it far longer than any list of facts."],
];
const CHAPTERS = ["The hook", "The mechanism", "Why the obvious answer misleads", "A concrete example", "The common mistake", "The deciding constraint", "Putting it together"];

export function generateDraft(topic, niche, mode) {
  const t = (topic || "this topic").trim().replace(/\.$/, "");
  const T = t.charAt(0).toUpperCase() + t.slice(1);
  const lower = t.charAt(0).toLowerCase() + t.slice(1);
  const rnd = seededRand(hashStr((t + niche).toLowerCase()));
  const nPoints = mode === "shorts" ? 3 : 5;
  const start = Math.floor(rnd() * POINTS.length);
  const points = Array.from({ length: nPoints }, (_, i) => POINTS[(start + i) % POINTS.length]);
  const fill = (s) => s.replaceAll("{T}", T).replaceAll("{t}", lower);
  const scenes = [{ text: fill(HOOKS[Math.floor(rnd() * HOOKS.length)]), headline: t.slice(0, 42), query: t, chapter: CHAPTERS[0] }];
  points.forEach(([headline, body], i) => {
    scenes.push({ text: fill(body), headline, query: `${t.replace(/^how /i, "")} explained`, chapter: i === 0 || rnd() < 0.4 ? CHAPTERS[Math.min(1 + i, CHAPTERS.length - 1)] : "" });
  });
  scenes.push({
    text: `That's the whole picture: not a trick, just a mechanism, an example, and one constraint. If that made ${lower} click for you, subscribe — one idea like this, properly explained, every week.`,
    headline: "The takeaway", query: t, chapter: "",
  });
  const short = t.length <= 52 ? t : t.slice(0, 49) + "…";
  return {
    title: short,
    titles: [short, `${T}: the one idea that makes it click`, `What nobody tells you about ${T}`],
    scenes,
    provider: "draft",
  };
}

const RISKY = [
  [/guaranteed[^.]{0,40}\b(profit|return|income|money|rich)\b/i, "“Guaranteed money/profit” claims are restricted by YouTube."],
  [/get rich (quick|fast)/i, "“Get rich quick” framing triggers misleading-content review."],
  [/\b(cures?|heals?|treats?)\s+(cancer|diabetes|all diseases)\b/i, "Unsubstantiated medical cure claim."],
  [/double your money/i, "“Double your money” promise rejected."],
  [/clone\s+(the\s+)?voice\s+of/i, "Voice cloning a real person without consent is blocked."],
];

export function checkCompliance(script) {
  const blockers = []; const warnings = [];
  const text = script.scenes.map((s) => s.text).join(" ");
  const words = text.split(/\s+/).filter(Boolean).length;
  if (words < 60) blockers.push(`Script is only ${words} words — too thin to monetize. Expand it.`);
  if (script.scenes.length < 3) blockers.push("Fewer than 3 scenes — add real structure (hook, body, payoff).");
  for (const [re, msg] of RISKY) if (re.test(text)) blockers.push(msg);
  const first = script.scenes[0]?.text?.toLowerCase() || "";
  if (!/(^|\s)(imagine|what if|here's|stop|most people|actually|think about|nobody tells)|(\?)/.test(first.split(/\s+/).slice(0, 25).join(" ")))
    warnings.push("Weak opening hook — first 5 seconds decide retention. Add a question or surprising claim.");
  const sentences = text.split(/(?<=[.!?])\s+/).filter(Boolean);
  const dup = sentences.length ? 1 - new Set(sentences).size / sentences.length : 0;
  if (dup > 0.15) blockers.push("Repeated sentences inside the script.");
  if (script.provider === "draft") warnings.push("This is an auto-draft. Rewrite scenes in your own words/examples before publishing to YouTube — that's what YouTube reviewers check.");
  if (!script.title?.trim()) blockers.push("Add a title.");
  if ((script.title || "").length > 100) blockers.push("Title is over YouTube's 100-character limit.");
  const score = Math.max(0, 100 - blockers.length * 25 - warnings.length * 6);
  return { blockers, warnings, score: blockers.length ? Math.min(score, 49) : score, words };
}

export function estDuration(script) {
  const words = script.scenes.reduce((n, s) => n + (s.text || "").split(/\s+/).filter(Boolean).length, 0);
  return Math.round((words / 2.6) * 10) / 10;
}

export function buildSrt(scenes, durations) {
  const ts = (sec) => {
    let ms = Math.round(sec * 1000);
    const h = Math.floor(ms / 3600000); ms -= h * 3600000;
    const m = Math.floor(ms / 60000); ms -= m * 60000;
    const s = Math.floor(ms / 1000);
    return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")},${String(ms - s * 1000).padStart(3, "0")}`;
  };
  let t = 0; const out = []; let idx = 1;
  scenes.forEach((sc, i) => {
    const dur = durations[i] || 3;
    const words = (sc.text || "").split(/\s+/).filter(Boolean);
    const chunks = []; for (let k = 0; k < words.length; k += 7) chunks.push(words.slice(k, k + 7).join(" "));
    const total = chunks.reduce((n, c) => n + c.split(" ").length, 0) || 1;
    let ct = t;
    for (const c of chunks) { const span = (dur * c.split(" ").length) / total; out.push(`${idx++}\n${ts(ct)} --> ${ts(ct + span)}\n${c}\n`); ct += span; }
    t += dur;
  });
  return out.join("\n");
}
