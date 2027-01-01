/* =====================================================================
   lib.js — pure helpers shared by every page. No DOM access here, so
   these functions are unit-testable with node (see tools/test-lib.mjs).
   All "fake UTC" times below render New-York wall-clock directly on the
   chart axis (standard exchange-time display) — see nyToFakeSec().
   ===================================================================== */

/** NY session constants — MUST mirror engine/strategy.py (display only). */
export const NY = { RANGE_MIN: 570, ENTRY_END: 599, EXIT_MIN: 960 };

/** US Eastern UTC offset (-4 EDT / -5 EST) for a UTC millisecond instant. */
export function dstOffsetEt(utcMs) {
  const y = new Date(utcMs).getUTCFullYear();
  const firstSun = (dow) => ((7 - dow) % 7) + 1;
  const dstStart = Date.UTC(y, 2, firstSun(new Date(Date.UTC(y, 2, 1)).getUTCDay()) + 7, 7); // 2nd Sun Mar 07:00Z
  const dstEnd = Date.UTC(y, 10, firstSun(new Date(Date.UTC(y, 10, 1)).getUTCDay()), 6);     // 1st Sun Nov 06:00Z
  return utcMs >= dstStart && utcMs < dstEnd ? -4 : -5;
}

/** Current New-York wall-clock parts for a UTC instant.
    nyMs = midnight (UTC-of-NY-date) so callers can add wall minutes once. */
export function nyParts(nowMs) {
  const off = dstOffsetEt(nowMs);
  const d = new Date(nowMs + off * 3600e3);
  const day = d.toISOString().slice(0, 10);
  const minute = d.getUTCHours() * 60 + d.getUTCMinutes();
  const y = d.getUTCFullYear(), mo = d.getUTCMonth(), da = d.getUTCDate();
  const dow = new Date(Date.UTC(y, mo, da)).getUTCDay();
  return { day, minute, off, dow, nyMs: Date.UTC(y, mo, da) };
}

export const pad2 = (n) => String(n).padStart(2, "0");
export const hhmm = (minute) => `${pad2(Math.floor(minute / 60) % 24)}:${pad2(minute % 60)}`;

/** IST clock label for a NY minute given that day's ET offset. */
export function istFromNyMinute(nyMinute, off) {
  return hhmm(Math.floor((nyMinute + 330 - off * 60) % 1440));
}

export function dayUtcMs(day) {
  const [y, m, d] = day.split("-").map(Number);
  return Date.UTC(y, m - 1, d);
}
/** NY wall-clock time rendered as a UTC second — chart axis shows ET times. */
export function nyToFakeSec(day, minute) {
  return Math.floor(dayUtcMs(day) / 1000 + minute * 60);
}

/** Milliseconds until the next NY 09:30 weekday open (ORB session). */
export function nextOpenCountdown(nowMs) {
  const { nyMs, minute } = nyParts(nowMs);
  const wallNow = nyMs + minute * 60000;
  for (let k = 0; k < 7; k++) {
    const openWall = nyMs + k * 86400e3 + 570 * 60000; // 09:30 NY wall time, k days ahead
    const wd = new Date(openWall).getUTCDay();
    if (wd === 0 || wd === 6) continue;
    const delta = openWall - wallNow;
    if (delta > 0) return delta;
  }
  return null;
}

/** Display-only market session status (PAXG trades ~24×5 + weekends). */
export function sessionStatus(nowMs) {
  const { minute, dow } = nyParts(nowMs);
  if (dow === 0 || dow === 6) return { code: "CLOSED", label: "Weekend", live: false };
  if (minute >= NY.RANGE_MIN && minute < NY.EXIT_MIN) return { code: "LIVE", label: "NYSE session", live: true };
  if (minute >= 1020 && minute < 1080) return { code: "BREAK", label: "5pm ET break", live: false };
  return { code: "OPEN", label: "Open · off-session", live: false };
}

/** Aggregate 1-minute candles into tf-minute bars (real data, resampled). */
export function aggregateCandles(cs, tf) {
  if (!cs || !cs.length) return [];
  if (tf === 1) return cs.map((c) => ({ time: nyToFakeSec(c.day, c.minute), open: c.open, high: c.high, low: c.low, close: c.close }));
  const map = new Map();
  for (const c of cs) {
    const b = c.minute - (c.minute % tf);
    const key = c.day + "|" + b;
    let o = map.get(key);
    if (!o) map.set(key, { time: nyToFakeSec(c.day, b), open: c.open, high: c.high, low: c.low, close: c.close });
    else { o.high = Math.max(o.high, c.high); o.low = Math.min(o.low, c.low); o.close = c.close; }
  }
  return [...map.values()].sort((a, b) => a.time - b.time);
}

/** ATR(14) on 1-minute candles, in $ — null when insufficient data. */
export function atr14(cs) {
  if (!cs || cs.length < 15) return null;
  let s = 0;
  for (let i = cs.length - 14; i < cs.length; i++) {
    const p = cs[i - 1], c = cs[i];
    s += Math.max(c.high - c.low, Math.abs(c.high - p.close), Math.abs(c.low - p.close));
  }
  return s / 14;
}

/** Attach the honest net R-multiple to each trade (pnl / dollar-risk). */
function withR(t) {
  const risk = (+t.r || 0) * (+t.oz || 0);
  return { ...t, _r: risk > 0 ? +t.pnl_usd / risk : null };
}

/** All paper-account analytics from REAL recorded trades. */
export function computeStats(rawTrades, base) {
  const trades = [...(rawTrades || [])].sort((a, b) => (a.day < b.day ? -1 : 1)).map(withR);
  const t = trades;
  const n = t.length;
  const wins = t.filter((x) => +x.pnl_usd > 0);
  const losses = t.filter((x) => +x.pnl_usd <= 0);
  const pnl = t.reduce((s, x) => s + +x.pnl_usd, 0);
  const grossW = wins.reduce((s, x) => s + +x.pnl_usd, 0);
  const grossL = Math.abs(losses.reduce((s, x) => s + +x.pnl_usd, 0));

  const curve = [{ i: 0, equity: base }];
  let eq = base;
  t.forEach((x, i) => {
    eq = +x.equity_after || eq + +x.pnl_usd;
    curve.push({ i: i + 1, equity: eq, day: x.day });
  });

  let peak = base, dd = 0, ddp = 0;
  for (const p of curve) {
    peak = Math.max(peak, p.equity);
    const d = peak - p.equity;
    if (d > dd) { dd = d; ddp = peak > 0 ? (d / peak) * 100 : 0; }
  }

  let maxW = 0, maxL = 0, cw = 0, cl = 0;
  for (const x of t) {
    if (+x.pnl_usd > 0) { cw++; cl = 0; } else { cl++; cw = 0; }
    maxW = Math.max(maxW, cw); maxL = Math.max(maxL, cl);
  }

  const months = new Map();
  for (const x of t) months.set(x.day.slice(0, 7), (months.get(x.day.slice(0, 7)) || 0) + +x.pnl_usd);
  let cum = 0;
  const monthly = [...months.entries()].sort().map(([ym, p]) => {
    const startEq = base + cum; cum += p;
    return { ym, pnl: p, retPct: startEq > 0 ? (p / startEq) * 100 : null };
  });

  const daily = [...new Map(t.map((x) => [x.day, +x.pnl_usd]).map(([k, v]) => [k, v]))]
    .map(([day, p]) => ({ day, pnl: p })).sort((a, b) => (a.day < b.day ? -1 : 1));

  const rs = t.filter((x) => x._r !== null).map((x) => x._r);
  const bySide = (s) => {
    const arr = t.filter((x) => x.side === s);
    return { n: arr.length, wins: arr.filter((x) => +x.pnl_usd > 0).length,
             pnl: arr.reduce((a, x) => a + +x.pnl_usd, 0) };
  };

  return {
    n, wins: wins.length, losses: losses.length,
    winRate: n ? (wins.length / n) * 100 : null,
    pnl, grossW, grossL,
    pf: grossL > 0 ? grossW / grossL : (grossW > 0 ? Infinity : null),
    avgWin: wins.length ? grossW / wins.length : null,
    avgLoss: losses.length ? grossL / losses.length : null,
    avgR: rs.length ? rs.reduce((a, b) => a + b, 0) / rs.length : null,
    maxDD: dd, maxDDpct: ddp, maxW, maxL,
    long: bySide("BUY"), short: bySide("SELL"),
    curve, monthly, daily,
    tradesPerMonth: monthly.length ? n / monthly.length : null,
    equityNow: curve[curve.length - 1].equity,
    baseEquity: base,
  };
}

/* ------------------------------ formatting ------------------------------ */
export const fmtUsd = (x, d = 2) => x == null || Number.isNaN(+x) ? "—"
  : (x < 0 ? "−$" : "$") + Math.abs(+x).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
export const fmtUsdSigned = (x, d = 2) => x == null ? "—"
  : (x >= 0 ? "+$" : "−$") + Math.abs(+x).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
export const fmtPx = (x) => x == null ? "—" : (+x).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
export const fmtPct = (x, d = 2) => x == null ? "—" : (x >= 0 ? "+" : "−") + Math.abs(+x).toFixed(d) + "%";
export const fmtOz = (x) => x == null ? "—" : (+x).toLocaleString("en-US", { maximumFractionDigits: 1 }) + " oz";
export const fmtR = (x, d = 2) => x == null ? "—" : (x >= 0 ? "+" : "−") + Math.abs(+x).toFixed(d) + "R";
export const fmtAge = (ms) => {
  if (ms == null) return "—";
  const s = Math.max(0, Math.floor(ms / 1000));
  if (s < 90) return s + "s ago";
  const m = Math.floor(s / 60);
  if (m < 90) return m + "m ago";
  return Math.floor(m / 60) + "h " + (m % 60) + "m ago";
};

/** Human labels for engine state codes (display only). */
export const STATE_LABELS = {
  BOOTING: ["Booting", "wait"], PRE_OPEN: ["Pre-open — waiting for 09:30 NY", "wait"],
  RANGE_SET: ["Range set — watching for breakout", "wait"],
  IN_POSITION: ["In position", "pos"], ORDER_PENDING: ["Order working", "order"],
  TRADED: ["Traded — flat until tomorrow", "done"],
  SKIPPED_FILTER: ["No trade — range filter failed", "no"],
  SKIPPED_BOTH_BREAK: ["No trade — both sides broke at once", "no"],
  NO_CONFIRM: ["No trade — no confirmed breakout", "no"],
  DAY_DEAD: ["No trade — opposite side broke first", "no"],
  ORDER_EXPIRED: ["No trade — order expired unfilled", "no"],
  ORDER_CANCELLED: ["No trade — order cancelled", "no"],
  ORDER_REJECTED: ["No trade — signal too small vs range", "no"],
};

/** Today's signal verdict from engine state (display mapping, no logic). */
export function signalVerdict(st) {
  if (!st) return { label: "—", cls: "wait" };
  if (st.position) return { label: st.position.direction === 1 ? "BUY · IN POSITION" : "SELL · IN POSITION", cls: st.position.direction === 1 ? "buy" : "sell" };
  if (st.order) return { label: `${st.order.side} · ORDER WORKING`, cls: st.order.side === "BUY" ? "buy" : "sell" };
  const [label, cls] = STATE_LABELS[st.state] || [st.state, "wait"];
  return { label: cls === "no" ? "NO TRADE" : cls === "done" ? "TRADED · FLAT" : "WAIT", cls, sub: label };
}
