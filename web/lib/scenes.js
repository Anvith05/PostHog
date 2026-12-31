// Canvas-generated visuals — same design language as the Python renderer
// (solid colour + pattern shapes + amber chip), generated in the browser.

function seededRand(seed) {
  let a = seed || 1;
  return () => { a |= 0; a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}
function hashStr(s) { let h = 2166136261; for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return h >>> 0; }

function wrap(ctx, text, maxW) {
  const words = text.split(/\s+/); const lines = []; let cur = "";
  for (const w of words) {
    const trial = cur ? cur + " " + w : w;
    if (ctx.measureText(trial).width <= maxW || !cur) cur = trial; else { lines.push(cur); cur = w; }
  }
  if (cur) lines.push(cur);
  return lines;
}

export function drawScene(ctx, scene, index, W, H, palette, accent) {
  const rgb = `rgb(${palette[0]},${palette[1]},${palette[2]})`;
  ctx.fillStyle = rgb; ctx.fillRect(0, 0, W, H);
  const rnd = seededRand(hashStr(scene.text + index));
  // soft pattern circles
  ctx.fillStyle = "rgba(255,255,255,0.07)";
  for (let i = 0; i < 7; i++) {
    const r = (40 + rnd() * 140) * (W / 1280);
    ctx.beginPath(); ctx.arc(rnd() * W, rnd() * H * 0.5, r, 0, Math.PI * 2); ctx.fill();
  }
  // rising bars motif (bottom right)
  const bars = 9; const bw = W * 0.012;
  for (let i = 0; i < bars; i++) {
    const bh = H * 0.10 * (0.4 + rnd()) * (0.7 + (i / bars) * 0.6);
    const x = W * 0.70 + i * (W * 0.25 / bars);
    ctx.fillStyle = accent; ctx.globalAlpha = 0.55;
    ctx.beginPath(); ctx.roundRect(x, H - bh - H * 0.09, bw * 1.6, bh, 8 * W / 1280); ctx.fill();
    ctx.globalAlpha = 1;
  }
  const margin = W * 0.13;
  // kicker chip with scene number — inside the Ken Burns safe margin
  const chipW = W * 0.085, chipH = H * 0.045;
  ctx.fillStyle = accent;
  ctx.beginPath(); ctx.roundRect(margin, H * 0.11, chipW, chipH, chipH / 2); ctx.fill();
  ctx.fillStyle = "#191919";
  ctx.font = `700 ${Math.round(H * 0.028)}px system-ui, Arial, sans-serif`;
  ctx.textAlign = "center"; ctx.textBaseline = "middle";
  ctx.fillText(String(index + 1).padStart(2, "0"), margin + chipW / 2, H * 0.11 + chipH / 2 + 1);
  // headline
  const headSize = Math.round(W * (W >= H ? 0.052 : 0.075));
  ctx.font = `800 ${headSize}px system-ui, Arial, sans-serif`;
  ctx.textAlign = "left"; ctx.textBaseline = "top";
  const lines = wrap(ctx, scene.headline || scene.text.slice(0, 60), W * 0.74).slice(0, 4);
  let y = H * 0.21;
  for (const line of lines) {
    ctx.lineWidth = Math.max(2, headSize * 0.08); ctx.strokeStyle = "rgba(0,0,0,0.45)";
    ctx.strokeText(line, margin, y);
    ctx.fillStyle = "#FFFFFF"; ctx.fillText(line, margin, y);
    y += headSize * 1.22;
  }
}

export function sceneImageBlob(scene, index, W, H, palette, accent) {
  const c = document.createElement("canvas"); c.width = W; c.height = H;
  drawScene(c.getContext("2d"), scene, index, W, H, palette, accent);
  return new Promise((res) => c.toBlob(res, "image/png"));
}

export function drawCaption(ctx, text, W, H) {
  const fontSize = Math.max(20, Math.round(W * 0.030));
  ctx.font = `700 ${fontSize}px system-ui, Arial, sans-serif`;
  const lines = wrap(ctx, text, W * 0.80).slice(0, 2);
  const lh = fontSize * 1.3; const boxH = lh * lines.length + 28;
  const y0 = H - 170 - boxH / 2 + 60;
  ctx.fillStyle = "rgba(0,0,0,0.78)";
  ctx.beginPath(); ctx.roundRect(W * 0.06, y0, W * 0.88, boxH, 18); ctx.fill();
  ctx.fillStyle = "#FFFFFF"; ctx.textAlign = "center"; ctx.textBaseline = "top";
  lines.forEach((line, i) => ctx.fillText(line, W / 2, y0 + 14 + i * lh));
}

export function captionPng(text, W) {
  const H = 150;
  const c = document.createElement("canvas"); c.width = W; c.height = H;
  const ctx = c.getContext("2d");
  const fontSize = Math.max(20, Math.round(W * 0.030));
  ctx.font = `700 ${fontSize}px system-ui, Arial, sans-serif`;
  const lines = wrap(ctx, text, W * 0.80).slice(0, 2);
  const lh = fontSize * 1.3; const boxH = lh * lines.length + 28;
  const y0 = (H - boxH) / 2;
  ctx.fillStyle = "rgba(0,0,0,0.78)";
  ctx.beginPath(); ctx.roundRect(W * 0.06, y0, W * 0.88, boxH, 18); ctx.fill();
  ctx.fillStyle = "#FFFFFF"; ctx.textAlign = "center"; ctx.textBaseline = "top";
  lines.forEach((line, i) => ctx.fillText(line, W / 2, y0 + 14 + i * lh));
  return new Promise((res) => c.toBlob(res, "image/png"));
}

export function thumbnailBlob(title, palette, accent) {
  const W = 1280, H = 720;
  const c = document.createElement("canvas"); c.width = W; c.height = H;
  const ctx = c.getContext("2d");
  ctx.fillStyle = `rgb(${palette[0]},${palette[1]},${palette[2]})`; ctx.fillRect(0, 0, W, H);
  // target rings motif on the right
  const cx = W * 0.80, cy = H / 2;
  ctx.fillStyle = accent; ctx.beginPath(); ctx.arc(cx, cy, 190, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = `rgb(${palette[0]},${palette[1]},${palette[2]})`; ctx.beginPath(); ctx.arc(cx, cy, 120, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = accent; ctx.beginPath(); ctx.arc(cx, cy, 42, 0, Math.PI * 2); ctx.fill();
  const phrase = (title || "Watch this").replace(/\[(.*?)\]/g, "$1").toUpperCase()
    .split(/\s+/).filter((w) => !["HOW", "THE", "A", "AN", "WHAT", "WHY"].includes(w)).slice(0, 5).join(" ") || "WATCH THIS";
  ctx.font = `900 92px system-ui, Arial, sans-serif`;
  const lines = wrap(ctx, phrase, W * 0.58).slice(0, 3);
  let y = H * 0.28;
  for (const line of lines) {
    ctx.lineWidth = 7; ctx.strokeStyle = "#000000"; ctx.strokeText(line, W * 0.07, y);
    ctx.fillStyle = "#FFFFFF"; ctx.fillText(line, W * 0.07, y);
    y += 105;
  }
  ctx.fillStyle = accent; ctx.beginPath(); ctx.roundRect(W * 0.07, y + 6, 220, 18, 9); ctx.fill();
  return new Promise((res) => c.toBlob(res, "image/png"));
}
