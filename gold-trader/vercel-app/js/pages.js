/* =====================================================================
   pages.js — renderers for the five pages (Overview, Workspace, History,
   Analytics, Settings). Everything displayed is derived from the live
   engine payloads (state / trades / candles) — no mock data anywhere.
   ===================================================================== */
import { store, pollAll, runEngineTick, prefs, savePrefs, PAGES, toast,
         toggleReplay, replayActive, replayDay } from "./app.js";
import {
  computeStats, aggregateCandles, atr14, sessionStatus, nyParts, hhmm,
  fmtUsd, fmtUsdSigned, fmtPx, fmtPct, fmtOz, fmtR, fmtAge,
  signalVerdict, istFromNyMinute, NY,
} from "./lib.js";
import { TerminalChart, makeLineChart, makeHistChart, aggregate } from "./chart.js";
import { JOURNAL } from "./journal/index.js";

/* ------------------------------- helpers ------------------------------- */
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const kv = (k, v, cls = "") => `<div class="kv ${cls}"><span>${k}</span><b>${v}</b></div>`;
const skeleton = (h = 120) => `<div class="skel" style="height:${h}px"></div>`;
let activePage = "overview";

export function renderActivePage(_topic, page = null) {
  activePage = page || (location.hash.replace("#", "") || "overview");
  if (!PAGES.includes(activePage)) activePage = "overview";
  try {
    ({ overview: renderOverview, workspace: renderWorkspace, history: renderHistory,
       analytics: renderAnalytics, settings: renderSettings }[activePage])();
  } catch (e) {
    console.error("render failed:", e);
    const bar = document.getElementById("connbar");
    if (bar) {
      bar.className = "connbar err";
      bar.innerHTML = `<span class="conn-dot"></span><span class="conn-txt">Render error on ${activePage} page — ${String(e.message || e)}</span>`;
      bar.classList.remove("hidden");
    }
  }
  document.dispatchEvent(new CustomEvent("page:shown"));
}

/* ============================== OVERVIEW ============================== */
function renderOverview() {
  const st = store.state, cs = store.candles;
  const mk = $("ov-market");
  if (!st) { mk.innerHTML = skeleton(150); $("ov-signal").innerHTML = skeleton(220); $("ov-spark").innerHTML = ""; $("ov-setup").innerHTML = skeleton(200); $("ov-account").innerHTML = skeleton(160); $("ov-events").innerHTML = skeleton(140); return; }

  const { day, off } = nyParts(Date.now());
  const todayCs = cs.filter((c) => c.day === day);
  const win = todayCs.length >= 2 ? todayCs : cs;
  const hi = win.length ? Math.max(...win.map((c) => c.high)) : null;
  const lo = win.length ? Math.min(...win.map((c) => c.low)) : null;
  const atr = atr14(cs);
  const sess = sessionStatus(Date.now());
  const base = baseEquity(st);
  const stats = computeStats(store.trades, base);
  const first = win.length ? win[0].open : null;
  const chg = first && st.spot ? ((st.spot - first) / first) * 100 : null;
  const age = store.lastOk.state ? Date.now() - store.lastOk.state : null;

  mk.innerHTML = metricCard("XAU/USD", fmtPx(st.spot), "spot · PAXG/USDT feed", "gold") +
    metricCard("Δ window", chg == null ? "—" : fmtPct(chg), chg == null ? "waiting for candles" : "vs window open " + fmtPx(first), chg >= 0 ? "up" : "down") +
    metricCard("High (window)", fmtPx(hi), "real session high", "up") +
    metricCard("Low (window)", fmtPx(lo), "real session low", "down") +
    metricCard("ATR(14) · 1m", atr == null ? "—" : "$" + atr.toFixed(2), "1-minute volatility (computed)", "") +
    metricCard("Session", `<span class="chip sess ${sess.live ? "live" : "off"}"><span class="dot ${sess.live ? "live" : "idle"}"></span>${sess.label}</span>`, "New York time basis", "") +
    metricCard("Next econ event", `<span class="unavail">Unavailable</span>`, "no calendar source connected", "") +
    metricCard("Feed", `${st.feed_ok ? '<span class="ok-text">Connected</span>' : '<span class="bad-text">Down</span>'}`, `${esc(st.feed_name)}${age ? " · tick " + fmtAge(age) : ""}`, "");

  $("ov-signal").innerHTML = signalCardHTML(st);
  bindSignalCard($("ov-signal"), st);

  // sparkline (real closes)
  const sparkData = cs.slice(-150).map((c) => ({ time: Math.floor(Date.UTC(+c.day.slice(0, 4), +c.day.slice(5, 7) - 1, +c.day.slice(8, 10)) / 1000 + c.minute * 60), value: c.close }));
  const spark = makeLineChart($("ov-spark"), sparkData, "#e3b341", 150);

  $("ov-setup").innerHTML = setupHTML(st);
  $("ov-account").innerHTML = accountHTML(st, stats);
  const ev = eventsHTML(st);
  $("ov-events").innerHTML = ev;
}

function metricCard(label, value, sub, cls) {
  return `<div class="metric">
    <div class="metric-l">${label}</div>
    <div class="metric-v ${cls}">${value}</div>
    <div class="metric-s">${sub}</div>
  </div>`;
}

/* ============================= WORKSPACE ============================== */
let terminal = null;
let wsTf = 1; // set from prefs on first render (module init must not touch app.js during circular import)
function renderWorkspace() {
  wsTf = prefs.chartTf || wsTf;
  const st = store.state, cs = store.candles;
  const chartBox = $("ws-chart");
  if (!terminal) {
    terminal = new TerminalChart(chartBox, $("ws-legend"));
    terminal.resize();
    bindTfBar();
  }
  terminal.setDay(st ? st.virtual_day : null);
  if (st) terminal.updateState(st, cs, st.events || []);
  else if (cs.length) terminal.setData(cs);

  bindReplayBtn();
  $("ws-right").innerHTML = st
    ? signalCardHTML(st) + orbHTML(st, cs) + setupHTML(st) + conditionsHTML(st, cs)
    : skeleton(600);
  bindSignalCard($("ws-right"), st);
  const empty = !cs.length;
  $("ws-empty").classList.toggle("hidden", !empty);
  chartBox.classList.toggle("hidden", empty);
  if (empty) $("ws-empty").innerHTML = `<div class="empty"><div class="empty-ic">🛰️</div><b>No candle data from the engine yet</b><p>The cron tick populates candles from the live feed every minute.<br>If this persists, check the Supabase engine and Vercel rewrites.</p><button class="btn" onclick="location.reload()">Retry</button></div>`;
}
function bindTfBar() {
  document.querySelectorAll("#ws-tf .seg-btn").forEach((b) => {
    b.onclick = () => {
      wsTf = +b.dataset.tf;
      prefs.chartTf = wsTf; savePrefs();
      document.querySelectorAll("#ws-tf .seg-btn").forEach((x) => x.classList.toggle("on", x === b));
      terminal.setTf(wsTf, store.candles);
      terminal.fit();
    };
    b.classList.toggle("on", +b.dataset.tf === wsTf);
  });
  $("ws-fit").onclick = () => terminal.fit();
}
function bindReplayBtn() {
  const rb = $("ws-replay");
  if (!rb) return;
  const on = replayActive();
  rb.classList.toggle("on", on);
  rb.textContent = on ? `● Replay ${replayDay()} — back to live` : "Replay last traded session";
  if (rb.dataset.bound) return;
  rb.dataset.bound = "1";
  rb.onclick = () => {
    const nowReplay = toggleReplay();
    toast(nowReplay ? "gold" : "blue", nowReplay ? "Replay loaded" : "Back to live",
      nowReplay ? `Showing recorded session ${replayDay()} — real market data evaluated by the exact ORB rules.`
                : "Reloading live engine data…");
    renderWorkspace();
  };
}

/* shared signal card */
function lastSignalPayload(st) {
  const sig = (st && st.events || []).filter((e) => e.type === "SIGNAL_ORDER_PLACED").slice(-1)[0];
  const p = sig && sig.payload;
  return p && p.order != null
    ? { side: p.side, order: p.order, stop: p.stop, target: p.target, R: p.R, oz: p.oz, _log: true }
    : null;
}
function signalCardHTML(st) {
  const v = signalVerdict(st);
  const o = st.order || (st.position ? { side: st.position.direction === 1 ? "BUY" : "SELL", order: st.position.entry, stop: st.position.stop, target: st.position.target, R: st.position.R, oz: st.position.oz } : null) || lastSignalPayload(st);
  const sigEv = (st.events || []).filter((e) => e.type === "SIGNAL_ORDER_PLACED").slice(-1)[0];
  const conf = sigEv ? "Confirmed — candle closed through the range (engine rule)" :
    st.state === "RANGE_SET" ? "Waiting for a close through 09:30 range (09:31–09:59 NY window)" :
    st.state === "PRE_OPEN" ? "Range forms at 09:30 NY" : "—";
  const dir = sigEv ? (sigEv.payload.side === "BUY" ? "Bullish (above range)" : "Bearish (below range)") : "—";
  const [stLabel] = findStateLabel(st.state);
  const conf2 = st.position ? "In position — managing to stop/target" : conf;
  return `
  <div class="card signal-card ${v.cls}" id="sig-card">
    <div class="card-h"><h3>Today's signal</h3><span class="chip state">${esc(stLabel)}</span></div>
    <div class="sig-verdict ${v.cls}">${esc(v.label)}</div>
    ${v.sub ? `<div class="sig-sub">${esc(v.sub)}</div>` : ""}
    <div class="kv"><span>Breakout direction</span><b>${esc(dir)}</b></div>
    <div class="kv"><span>Confirmation</span><b>${esc(conf2)}</b></div>
    <div class="kv"><span>Confidence score</span><b class="dim">— not computed by engine</b></div>
    ${o ? `
    <div class="sig-levels">
      <div class="lvl"><label>Entry</label><b class="blue">${fmtPx(o.order ?? o.entry)}</b></div>
      <div class="lvl"><label>Stop</label><b class="down">${fmtPx(o.stop)}</b></div>
      <div class="lvl"><label>Target · 1:3</label><b class="up">${fmtPx(o.target)}</b></div>
    </div>
    ${o._log ? `<div class="kv"><span>Levels source</span><b class="dim">engine event log · session closed</b></div>` : ""}` : ""}
    ${st.position ? `<div class="banner-inline up">Managing open paper position to stop/target.</div>` : ""}
  </div>`;
}
function bindSignalCard(root, st) {
  if (!root || !st || !st.order) return;
  const btn = root.querySelector("#sig-copy");
  if (btn) btn.onclick = () => {
    const o = st.order;
    navigator.clipboard?.writeText(`XAUUSD ${o.side} @ ${o.order} SL ${o.stop} TP ${o.target} (${o.oz} oz)`)
      .then(() => toast("blue", "Copied", "Order ticket copied to clipboard."));
  };
}
function findStateLabel(code) {
  const M = { BOOTING: "Booting", PRE_OPEN: "Pre-open", RANGE_SET: "Range set", IN_POSITION: "In position",
    ORDER_PENDING: "Order working", TRADED: "Traded · flat", SKIPPED_FILTER: "Filter failed",
    SKIPPED_BOTH_BREAK: "Both-break skip", NO_CONFIRM: "No confirm", DAY_DEAD: "Day dead",
    ORDER_EXPIRED: "Expired", ORDER_CANCELLED: "Cancelled", ORDER_REJECTED: "Rejected" };
  return [M[code] || code];
}

/* shared opening-range panel */
function orbHTML(st, cs) {
  const has = st.range_high != null && st.range_low != null;
  const h = has ? st.range_high - st.range_low : null;
  const need = (st.config?.spread ?? 0.45) * 10;
  const setEv = (st.events || []).some((e) => e.type === "RANGE_SET");
  const failEv = (st.events || []).some((e) => e.type === "FILTER_FAIL");
  const { minute, day } = nyParts(Date.now());
  const forming = st.virtual_day === day && minute < NY.RANGE_MIN && !setEv;
  const status = setEv ? `<span class="ok-text">Complete</span>`
    : failEv ? `<span class="bad-text">Complete — failed filter</span>`
    : forming ? `<span class="dim">Forms at 09:30 NY</span>` : `<span class="dim">—</span>`;
  const filter = failEv ? `<span class="bad-text">FAILED</span>`
    : setEv ? `<span class="ok-text">PASSED</span>`
    : `<span class="dim">Checked at range close</span>`;
  return `
  <div class="card">
    <div class="card-h"><h3>Opening range</h3><span class="chip gold-chip">09:30 NY</span></div>
    ${kv("ORB high", has ? fmtPx(st.range_high) : "—")}
    ${kv("ORB low", has ? fmtPx(st.range_low) : "—")}
    ${kv("Range size", h == null ? "—" : "$" + h.toFixed(2))}
    ${kv("Completion", status)}
    ${kv("Spread filter (≥10×)", `${filter} <span class="dim">needs ≥ $${need.toFixed(2)}</span>`)}
  </div>`;
}

/* shared trade-setup panel */
function setupHTML(st) {
  const o = st.position ? {
    entry: st.position.entry, stop: st.position.stop, target: st.position.target,
    R: st.position.R, oz: st.position.oz, side: st.position.direction === 1 ? "BUY" : "SELL",
  } : st.order || lastSignalPayload(st);
  const head = `<div class="card-h"><h3>Trade setup</h3>${o ? `<span class="chip ${o.side === "BUY" ? "up-chip" : "down-chip"}">${o.side}</span>${o._log ? `<span class="chip dim-chip">session closed</span>` : ""}` : `<span class="chip dim-chip">pending</span>`}</div>`;
  if (!o) {
    return `<div class="card">${head}
      <div class="empty small">No active setup. The engine publishes entry / stop / target here the moment a breakout confirms.</div>
    </div>`;
  }
  const rr = (o.R && o.stop != null && o.target != null && o.entry != null)
    ? Math.abs(o.target - o.entry) / Math.abs(o.entry - o.stop) : null;
  return `<div class="card">
    ${head}
    ${kv("Entry", fmtPx(o.order ?? o.entry), "blue-text")}
    ${kv("Stop loss", fmtPx(o.stop), "down")}
    ${kv("Target (1:3)", fmtPx(o.target), "up")}
    ${kv("Risk / reward", rr == null ? "1 : 3 (fixed)" : "1 : " + rr.toFixed(2))}
    ${kv("R (stop distance)", o.R == null ? "—" : "$" + (+o.R).toFixed(2))}
    ${kv("Position size", fmtOz(o.oz))}
    ${kv("Dollar risk", o.R != null && o.oz ? fmtUsd(o.R * o.oz, 0) + " (1% equity)" : "—")}
  </div>`;
}

/* shared market-conditions panel */
function conditionsHTML(st, cs) {
  const atr = atr14(cs);
  const spread = st.config?.spread ?? 0.45;
  const bps = st.spot ? (spread / st.spot) * 10000 : null;
  const sess = sessionStatus(Date.now());
  return `<div class="card">
    <div class="card-h"><h3>Market conditions</h3></div>
    ${kv("Volatility · ATR(14) 1m", atr == null ? `<span class="dim">waiting for candles</span>` : `$${atr.toFixed(2)} / min`)}
    ${kv("Spread assumption", `$${(+spread).toFixed(2)}${bps ? ` · ≈ ${bps.toFixed(1)} bps` : ""} <span class="dim">(TradeifyFX cost model)</span>`)}
    ${kv("Session", `<span class="chip sess ${sess.live ? "live" : "off"}"><span class="dot ${sess.live ? "live" : "idle"}"></span>${sess.label}</span>`)}
    ${kv("News warnings", `<span class="unavail">Unavailable</span> <span class="dim">— no calendar source connected</span>`)}
  </div>`;
}

/* shared account summary */
function baseEquity(st) {
  const pnl = store.trades.reduce((s, t) => s + +t.pnl_usd, 0);
  return (st?.equity ?? 5000) - pnl;
}
function accountHTML(st, stats) {
  const todayPnl = stats.daily.filter((d) => d.day === st.virtual_day).map((d) => d.pnl)[0];
  return `
  <div class="acc-grid">
    ${miniStat("Equity", fmtUsd(stats.equityNow), "gold")}
    ${miniStat("Starting balance", fmtUsd(stats.baseEquity), "")}
    ${miniStat("Total P&L", fmtUsdSigned(stats.pnl), stats.pnl >= 0 ? "up" : "down")}
    ${miniStat("Daily P&L", todayPnl == null ? "—" : fmtUsdSigned(todayPnl), todayPnl == null ? "" : todayPnl >= 0 ? "up" : "down")}
    ${miniStat("Trades", String(stats.n), "")}
    ${miniStat("Win rate", stats.winRate == null ? "—" : stats.winRate.toFixed(1) + "%", "")}
    ${miniStat("Avg R", fmtR(stats.avgR), "")}
    ${miniStat("Max drawdown", stats.maxDD > 0 ? fmtUsd(-stats.maxDD) + " · " + stats.maxDDpct.toFixed(1) + "%" : "—", "down")}
  </div>`;
}
const miniStat = (l, v, cls) => `<div class="mini"><span>${l}</span><b class="${cls}">${v}</b></div>`;

/* shared events list */
function eventsHTML(st) {
  const evs = (st.events || []).slice().reverse();
  if (!evs.length) return `<div class="empty small">No engine events yet today — the range forms at 09:30 NY.</div>`;
  return `<ul class="events">${evs.map((e) => {
    const p = e.payload || {};
    let txt = e.type.replaceAll("_", " ").toLowerCase();
    if (e.type === "SIGNAL_ORDER_PLACED") txt = `SIGNAL ${p.side} @ ${fmtPx(p.order)} · SL ${fmtPx(p.stop)} · TP ${fmtPx(p.target)} · ${p.oz} oz`;
    if (e.type === "RANGE_SET") txt = `09:30 range ${fmtPx(p.range_low)} → ${fmtPx(p.range_high)} ($${p.height}) — filter passed`;
    if (e.type === "FILTER_FAIL") txt = `range $${p.range} < 10× spread ($${p.need}) — day skipped`;
    if (e.type === "ENTRY_FILLED") txt = `FILLED ${p.side} @ ${fmtPx(p.entry)} (${p.oz} oz)`;
    if (e.type === "EXIT") txt = `EXIT ${p.reason} @ ${fmtPx(p.exit)} → ${fmtUsdSigned(p.pnl_usd)} (${fmtR(p.pnl_R)})`;
    const cls = e.type === "EXIT" ? (p.pnl_usd > 0 ? "up" : "down") : e.type === "SIGNAL_ORDER_PLACED" ? (p.side === "BUY" ? "up" : "down") : "";
    return `<li><span class="t">${hhmm(e.minute)} NY · ${e.ist}</span><span class="${cls}">${txt}</span></li>`;
  }).join("")}</ul>`;
}

/* ============================== HISTORY =============================== */
const f = { q: "", side: "ALL", res: "ALL", from: "", to: "", sortKey: "day", dir: -1, page: 0 };
const PAGE_SIZE = 12;
let histSrc = "live";       // "live" = engine's Supabase log · "bt" = backtest journal
let mChart = null;
function renderHistory() {
  const box = $("history-body");
  box.innerHTML = `
  <div class="src-tabs"><div class="seg" id="hist-src">
      <button class="seg-btn ${histSrc === "live" ? "on" : ""}" data-src="live">LIVE ENGINE</button>
      <button class="seg-btn ${histSrc === "bt" ? "on" : ""}" data-src="bt">BACKTEST JOURNAL</button>
    </div>
    <span class="dim small" id="hist-src-note">${histSrc === "live"
      ? "trades recorded by the running engine (Supabase)"
      : "every trade the unmodified engine took on real market minute data · regenerated by journal/run_journal.py"}</span></div>
  <div id="hist-list"></div>`;
  document.querySelectorAll("#hist-src .seg-btn").forEach((b) => {
    b.onclick = () => { histSrc = b.dataset.src; renderHistory(); };
  });
  if (histSrc === "bt") renderHistoryBT(); else renderHistoryLive();
}
function renderHistoryLive() {
  const box = $("hist-list");
  if (!store.state) { box.innerHTML = skeleton(320); return; }
  bindHistoryFilters();
  let rows = store.trades.map((t, i) => {
    const risk = (+t.r || 0) * (+t.oz || 0);
    return { ...t, seq: store.trades.length - i, _r: risk > 0 ? +t.pnl_usd / risk : null };
  });
  const q = f.q.toLowerCase();
  if (q) rows = rows.filter((t) => (`#${t.seq} ${t.day} ${t.side} ${t.reason}`).toLowerCase().includes(q));
  if (f.side !== "ALL") rows = rows.filter((t) => t.side === f.side);
  if (f.res === "W") rows = rows.filter((t) => +t.pnl_usd > 0);
  if (f.res === "L") rows = rows.filter((t) => +t.pnl_usd <= 0);
  if (f.from) rows = rows.filter((t) => t.day >= f.from);
  if (f.to) rows = rows.filter((t) => t.day <= f.to);
  rows.sort((a, b) => {
    const va = a[f.sortKey], vb = b[f.sortKey];
    const c = typeof va === "string" ? va.localeCompare(vb) : (va ?? 0) - (vb ?? 0);
    return f.dir * c;
  });
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  f.page = Math.min(f.page, pages - 1);
  const slice = rows.slice(f.page * PAGE_SIZE, f.page * PAGE_SIZE + PAGE_SIZE);
  const arrow = (k) => f.sortKey === k ? (f.dir < 0 ? " ↓" : " ↑") : "";
  box.innerHTML = `
  <div class="table-wrap">
  <table class="table" id="hist-table">
    <thead><tr>
      ${th("Trade ID", "seq")}${th("Date", "day")}<th>Session</th>${th("Dir", "side")}${th("Entry", "entry")}${th("Stop", "stop")}${th("Target", "target")}${th("Exit", "exit_px")}${th("Size", "oz")}${th("P&L", "pnl_usd")}${th("R", "_r")}${th("Result", "pnl_usd")}
    </tr></thead>
    <tbody>
    ${slice.length ? slice.map((t, i) => `
      <tr tabindex="0" data-idx="${t.seq}" class="trade-row">
        <td class="dim">#${t.seq}</td><td>${t.day}</td><td class="dim">NY AM</td>
        <td class="${t.side === "BUY" ? "up" : "down"}">${t.side === "BUY" ? "▲ BUY" : "▼ SELL"}</td>
        <td class="num">${fmtPx(t.entry)}</td><td class="num down">${fmtPx(t.stop)}</td>
        <td class="num up">${fmtPx(t.target)}</td><td class="num">${fmtPx(t.exit_px)}</td>
        <td class="num">${fmtOz(t.oz)}</td>
        <td class="num ${+t.pnl_usd > 0 ? "up" : "down"}">${fmtUsdSigned(t.pnl_usd)}</td>
        <td class="num ${t._r > 0 ? "up" : "down"}">${fmtR(t._r)}</td>
        <td><span class="chip ${+t.pnl_usd > 0 ? "up-chip" : "down-chip"}">${+t.pnl_usd > 0 ? "WIN" : "LOSS"}</span></td>
      </tr>`).join("") : `<tr><td colspan="12"><div class="empty small">No trades match the filters. ${store.trades.length ? "" : "The engine records a trade on each executed signal day."}</div></td></tr>`}
    </tbody>
  </table></div>
  <div class="pager">
    <span class="dim">${rows.length} trade${rows.length === 1 ? "" : "s"}</span>
    <button class="btn tiny" id="pg-prev" ${f.page === 0 ? "disabled" : ""}>← Prev</button>
    <span>page ${f.page + 1} / ${pages}</span>
    <button class="btn tiny" id="pg-next" ${f.page >= pages - 1 ? "disabled" : ""}>Next →</button>
  </div>`;
  function th(label, key) { return `<th class="sortable" data-k="${key}">${label}${arrow(key)}</th>`; }
  box.querySelectorAll(".sortable").forEach((el) => el.onclick = () => {
    const k = el.dataset.k;
    if (f.sortKey === k) f.dir *= -1; else { f.sortKey = k; f.dir = -1; }
    renderHistory();
  });
  $("pg-prev").onclick = () => { f.page--; renderHistory(); };
  $("pg-next").onclick = () => { f.page++; renderHistory(); };
  box.querySelectorAll(".trade-row").forEach((tr) => {
    const open = () => openTradeModal(rows.find((r) => r.seq === +tr.dataset.idx));
    tr.onclick = open;
    tr.onkeydown = (e) => { if (e.key === "Enter") open(); };
  });
}
/* BACKTEST journal — generated by gold-trader/journal/run_journal.py (engine over
   real minute data); every row links to that session's recorded candle chart. */
function renderHistoryBT() {
  const box = $("hist-list");
  bindHistoryFilters();
  const all = (typeof JOURNAL !== "undefined" && JOURNAL && JOURNAL.trades) || [];
  let rows = all.map((t, i) => {
    const risk = (+t.r || 0) * (+t.oz || 0);
    return { ...t, seq: i + 1, _r: risk > 0 ? +t.pnl_usd / risk : null };
  });
  const q = f.q.toLowerCase();
  if (q) rows = rows.filter((t) => (`#${t.seq} ${t.day} ${t.side} ${t.reason}`).toLowerCase().includes(q));
  if (f.side !== "ALL") rows = rows.filter((t) => t.side === f.side);
  if (f.res === "W") rows = rows.filter((t) => +t.pnl_usd > 0);
  if (f.res === "L") rows = rows.filter((t) => +t.pnl_usd <= 0);
  if (f.from) rows = rows.filter((t) => t.day >= f.from);
  if (f.to) rows = rows.filter((t) => t.day <= f.to);
  rows.sort((a, b) => {
    const va = a[f.sortKey], vb = b[f.sortKey];
    const c = typeof va === "string" ? va.localeCompare(vb) : (va ?? 0) - (vb ?? 0);
    return f.dir * c;
  });
  const pages = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  f.page = Math.min(f.page, pages - 1);
  const slice = rows.slice(f.page * PAGE_SIZE, f.page * PAGE_SIZE + PAGE_SIZE);
  const arrow = (k) => f.sortKey === k ? (f.dir < 0 ? " ↓" : " ↑") : "";
  box.innerHTML = `
  <div class="src-note">BACKTEST JOURNAL · <b>${all.length} engine trades</b> · window ${esc((typeof JOURNAL !== "undefined" && JOURNAL?.window?.[0]) || "—")} → ${esc((typeof JOURNAL !== "undefined" && JOURNAL?.window?.[1]) || "—")} · base $5,000 @ 1% risk compounded · <span class="dim">${esc((typeof JOURNAL !== "undefined" && JOURNAL?.source) || "real minute data")}</span> · click any row for the session chart</div>
  <div class="table-wrap">
  <table class="table" id="hist-table">
    <thead><tr>
      ${th("Trade ID", "seq")}${th("Date", "day")}${th("Dir", "side")}${th("Entry", "entry")}${th("Stop", "stop")}${th("Target", "target")}${th("Exit", "exit_px")}${th("Exit at", "exit_min")}${th("Size", "oz")}${th("P&L", "pnl_usd")}${th("R", "_r")}${th("Result", "pnl_usd")}
    </tr></thead>
    <tbody>
    ${slice.length ? slice.map((t) => `
      <tr tabindex="0" data-idx="${t.seq}" class="trade-row">
        <td class="dim">#${t.seq}</td><td>${t.day}</td>
        <td class="${t.side === "BUY" ? "up" : "down"}">${t.side === "BUY" ? "▲ BUY" : "▼ SELL"}</td>
        <td class="num">${fmtPx(t.entry)}</td><td class="num down">${fmtPx(t.stop)}</td>
        <td class="num up">${fmtPx(t.target)}</td><td class="num">${fmtPx(t.exit_px)}</td>
        <td class="dim num">${t.exit_min != null ? hhmm(t.exit_min) + " NY" : "—"}</td>
        <td class="num">${fmtOz(t.oz)}</td>
        <td class="num ${+t.pnl_usd > 0 ? "up" : "down"}">${fmtUsdSigned(t.pnl_usd)}</td>
        <td class="num ${t._r > 0 ? "up" : "down"}">${fmtR(t._r)}</td>
        <td><span class="chip ${+t.pnl_usd > 0 ? "up-chip" : "down-chip"}">${+t.pnl_usd > 0 ? "WIN" : "LOSS"}</span></td>
      </tr>`).join("") : `<tr><td colspan="12"><div class="empty small">No journal trades match the filters.</div></td></tr>`}
    </tbody>
  </table></div>
  <div class="pager">
    <span class="dim">${rows.length} trade${rows.length === 1 ? "" : "s"}</span>
    <button class="btn tiny" id="pg-prev" ${f.page === 0 ? "disabled" : ""}>← Prev</button>
    <span>page ${f.page + 1} / ${pages}</span>
    <button class="btn tiny" id="pg-next" ${f.page >= pages - 1 ? "disabled" : ""}>Next →</button>
  </div>`;
  function th(label, key) { return `<th class="sortable" data-k="${key}">${label}${arrow(key)}</th>`; }
  box.querySelectorAll(".sortable").forEach((el) => el.onclick = () => {
    const k = el.dataset.k;
    if (f.sortKey === k) f.dir *= -1; else { f.sortKey = k; f.dir = -1; }
    renderHistory();
  });
  $("pg-prev").onclick = () => { f.page--; renderHistory(); };
  $("pg-next").onclick = () => { f.page++; renderHistory(); };
  box.querySelectorAll(".trade-row").forEach((tr) => {
    const open = () => openJournalModal(rows.find((r) => r.seq === +tr.dataset.idx));
    tr.onclick = open;
    tr.onkeydown = (e) => { if (e.key === "Enter") open(); };
  });
}
function bindHistoryFilters() {
  const q = $("h-q"), side = $("h-side"), res = $("h-res"), from = $("h-from"), to = $("h-to"), reset = $("h-reset");
  if (q.dataset.bound) return;
  q.dataset.bound = "1";
  q.oninput = () => { f.q = q.value; f.page = 0; renderHistory(); };
  side.onchange = () => { f.side = side.value; f.page = 0; renderHistory(); };
  res.onchange = () => { f.res = res.value; f.page = 0; renderHistory(); };
  from.onchange = () => { f.from = from.value; renderHistory(); };
  to.onchange = () => { f.to = to.value; renderHistory(); };
  reset.onclick = () => { Object.assign(f, { q: "", side: "ALL", res: "ALL", from: "", to: "", page: 0 }); q.value = ""; side.value = "ALL"; res.value = "ALL"; from.value = ""; to.value = ""; renderHistory(); };
}
function tradeModalHTML(t, tag) {
  const risk = (+t.r || 0) * (+t.oz || 0);
  const off = nyParts(Date.UTC(+t.day.slice(0, 4), +t.day.slice(5, 7) - 1, +t.day.slice(8, 10), 15)).off;
  return `
    <div class="modal-back"></div>
    <div class="modal-card modal-wide" role="dialog" aria-modal="true">
      <div class="modal-h"><b>Trade #${t.seq} — ${t.day} · ${esc(tag)}</b><button class="btn tiny" id="m-close">Close ✕</button></div>
      <div class="chart-legend" id="m-legend"></div>
      <div class="m-chart" id="m-chart"></div>
      <div class="modal-grid">
        ${kv("Direction", `<span class="${t.side === "BUY" ? "up" : "down"}">${t.side}</span>`)}
        ${kv("Session", "New York · AM ORB")}
        ${kv("Entry", fmtPx(t.entry))}${kv("Stop loss", fmtPx(t.stop))}
        ${kv("Take profit (1:3)", fmtPx(t.target))}${kv("Exit price", fmtPx(t.exit_px))}
        ${kv("Exit reason", esc(t.reason))}${kv("Position size", fmtOz(t.oz))}
        ${kv("Risk (R × oz)", fmtUsd(risk))}${kv("P&L (net of costs)", fmtUsdSigned(t.pnl_usd))}
        ${kv("R multiple", fmtR(t._r))}${kv("Equity after", fmtUsd(t.equity_after))}
        ${t.fill_min != null ? kv("Filled at", `${hhmm(t.fill_min)} NY · ${istFromNyMinute(t.fill_min, off)} IST`) : ""}
        ${t.exit_min != null ? kv("Exited at", `${hhmm(t.exit_min)} NY · ${istFromNyMinute(t.exit_min, off)} IST`) : ""}
        ${t.range_high != null ? kv("09:30 range", `${fmtPx(t.range_low)} → ${fmtPx(t.range_high)}`) : ""}
      </div>
      <p class="dim small" id="m-note"></p>
    </div>`;
}
/* draw the session chart for a trade: real candles + OR band + entry/stop/target
   lines + SIGNAL / FILL / EXIT markers (all at the minutes the engine used) */
function mountModalChart(t, candles) {
  const st = {
    virtual_day: t.day, range_high: t.range_high ?? null, range_low: t.range_low ?? null,
    order: null,
    position: { direction: t.side === "BUY" ? 1 : -1, entry: t.entry, stop: t.stop, target: t.target, R: t.r, oz: t.oz },
    events: [
      { minute: t.confirm_min ?? t.fill_min, type: "SIGNAL_ORDER_PLACED",
        payload: { side: t.side, order: t.entry, stop: t.stop, target: t.target, R: t.r, oz: t.oz } },
      { minute: t.fill_min, type: "ENTRY_FILLED",
        payload: { side: t.side, entry: t.entry, stop: t.stop, target: t.target, R: t.r, oz: t.oz } },
      { minute: t.exit_min, type: "EXIT",
        payload: { reason: t.reason, exit: t.exit_px, pnl_usd: t.pnl_usd, pnl_R: t._r } },
    ],
  };
  if (mChart) { mChart.destroy(); mChart = null; }
  mChart = new TerminalChart($("m-chart"), $("m-legend"));
  mChart.setDay(t.day);
  mChart.updateState(st, candles, st.events);
  setTimeout(() => { if (mChart) { mChart.resize(); mChart.fit(); } }, 40);
}
function bindModalClose() {
  const modal = $("modal");
  const close = () => { if (mChart) { mChart.destroy(); mChart = null; } modal.classList.remove("open"); };
  modal.querySelector(".modal-back").onclick = close;
  modal.querySelector("#m-close").onclick = close;
  modal.querySelector("#m-close").focus();
}
function openTradeModal(t) {
  if (!t) return;
  const modal = $("modal");
  modal.innerHTML = tradeModalHTML(t, "LIVE ENGINE");
  modal.classList.add("open");
  bindModalClose();
  const dayCs = store.candles.filter((c) => c.day === t.day);
  if (dayCs.length > 60) {
    mountModalChart(t, dayCs);
    $("m-note").textContent = "Chart: real 1-minute candles for that session (from the live API window). Executed by the paper engine with the exact backtested rules — stop-first fills, spread + commission charged once.";
  } else {
    $("m-chart").innerHTML = `<div class="empty small">No candles for ${t.day} in the live API window — it only serves recent sessions. Per-day session charts live in the BACKTEST JOURNAL tab.</div>`;
    $("m-note").textContent = "Executed by the paper engine with the exact backtested rules — stop-first fills, spread + commission charged once.";
  }
}
async function openJournalModal(t) {
  if (!t) return;
  const modal = $("modal");
  modal.innerHTML = tradeModalHTML(t, "BACKTEST · engine journal");
  modal.classList.add("open");
  bindModalClose();
  $("m-note").textContent = "Loading that session's recorded candles…";
  try {
    const mod = await import(`./journal/day-${t.day}.js`);
    if (mChart || !$("m-chart")) return;      // closed while loading
    mountModalChart(t, mod.DAY.candles);
    $("m-note").textContent = "Chart: real recorded 1-minute market data for this session — entry, stop, target and the OR band are drawn where the engine actually filled and exited.";
  } catch (e) {
    if ($("m-chart")) $("m-chart").innerHTML = `<div class="empty small">Session candles for ${t.day} are not bundled.</div>`;
    if ($("m-note")) $("m-note").textContent = "Trade levels are engine-computed; the candle file for this day is missing.";
  }
}

/* ============================= ANALYTICS ============================== */
let eqChart = null, pnlChart = null, calMonth = null, anSrc = "live";
function renderAnalytics() {
  const box = $("analytics-body");
  if (!$("an-src")) {
    box.insertAdjacentHTML("afterbegin", `
      <div class="src-tabs"><div class="seg" id="an-src">
        <button class="seg-btn ${anSrc === "live" ? "on" : ""}" data-src="live">LIVE ENGINE</button>
        <button class="seg-btn ${anSrc === "bt" ? "on" : ""}" data-src="bt">BACKTEST JOURNAL</button>
      </div><span class="dim small" id="an-note"></span></div>`);
    document.querySelectorAll("#an-src .seg-btn").forEach((b) => {
      b.onclick = () => { anSrc = b.dataset.src; calMonth = null; renderAnalytics(); };
    });
  }
  document.querySelectorAll("#an-src .seg-btn").forEach((b) => b.classList.toggle("on", b.dataset.src === anSrc));
  const isBT = anSrc === "bt";
  const trades = isBT ? (JOURNAL?.trades || []) : store.trades;
  if (!isBT && !store.state) {
    for (const id of ["an-stats", "an-equity", "an-daily", "an-monthly", "an-calendar", "an-sides"]) {
      const el = $(id); if (el) el.innerHTML = skeleton(130);
    }
    $("an-note").textContent = "connecting to the live engine…";
    return;
  }
  const base = isBT ? (JOURNAL?.baseEquity || 5000) : baseEquity(store.state);
  const s = computeStats(trades, base);
  $("an-note").textContent = isBT
    ? `${trades.length} engine trades · ${JOURNAL?.window?.[0] || ""} → ${JOURNAL?.window?.[1] || ""} · real market minute data · base $5,000 @ 1% risk compounded`
    : `${trades.length} engine-recorded trades · live engine feed · base ${fmtUsd(base)}`;
  box.classList.remove("hidden");

  const cards = [
    ["Win rate", s.winRate == null ? "—" : s.winRate.toFixed(1) + "%", `${s.wins}W / ${s.losses}L`],
    ["Profit factor", s.pf == null ? "—" : s.pf === Infinity ? "∞" : s.pf.toFixed(2), `gross ${fmtUsd(s.grossW, 0)} / ${fmtUsd(s.grossL, 0)}`],
    ["Avg winning trade", s.avgWin == null ? "—" : fmtUsdSigned(s.avgWin), "net of costs"],
    ["Avg losing trade", s.avgLoss == null ? "—" : fmtUsdSigned(-s.avgLoss), "net of costs"],
    ["Avg R multiple", fmtR(s.avgR), "net P&L ÷ dollar risk"],
    ["Max drawdown", s.maxDD > 0 ? `−${fmtUsd(s.maxDD).slice(1)}` : "—", s.maxDD > 0 ? s.maxDDpct.toFixed(1) + "% of peak" : "no drawdown yet"],
    ["Streaks", s.n ? `${s.maxW}W · ${s.maxL}L` : "—", "max consecutive"],
    ["Frequency", s.tradesPerMonth == null ? "—" : s.tradesPerMonth.toFixed(1) + "/mo", "max 1 signal per day by design"],
  ];
  $("an-stats").innerHTML = cards.map(([l, v, sub]) =>
    `<div class="metric"><div class="metric-l">${l}</div><div class="metric-v ${String(v).startsWith("+") || String(v).startsWith("$") ? "" : ""}">${v}</div><div class="metric-s">${sub}</div></div>`).join("");

  // equity curve (real trades)
  const eqData = s.curve.map((p) => ({ time: p.day ? Math.floor(Date.UTC(+p.day.slice(0, 4), +p.day.slice(5, 7) - 1, +p.day.slice(8, 10)) / 1000) : null, value: p.equity })).filter((x) => x.time);
  if (!eqData.length && s.baseEquity) eqData.push({ time: Math.floor(Date.now() / 1000) - 86400, value: s.baseEquity });
  eqChart = makeLineChart($("an-equity"), eqData, "#2ebd85", 210);
  // daily pnl
  const pnlData = s.daily.map((d) => ({ time: Math.floor(Date.UTC(+d.day.slice(0, 4), +d.day.slice(5, 7) - 1, +d.day.slice(8, 10)) / 1000), value: d.pnl }));
  pnlChart = makeHistChart($("an-daily"), pnlData, 210);

  // monthly table
  $("an-monthly").innerHTML = s.monthly.length ? `
    <table class="table"><thead><tr><th>Month</th><th>P&L</th><th>Return</th></tr></thead><tbody>
    ${s.monthly.map((m) => `<tr><td>${m.ym}</td><td class="num ${m.pnl >= 0 ? "up" : "down"}">${fmtUsdSigned(m.pnl)}</td>
      <td class="num ${m.pnl >= 0 ? "up" : "down"}">${m.retPct == null ? "—" : fmtPct(m.retPct)}</td></tr>`).join("")}
    </tbody></table>` : `<div class="empty small">No closed trades yet — monthly returns appear after the first recorded trade.</div>`;

  // calendar heatmap
  if (calMonth == null) calMonth = s.daily.length ? s.daily[s.daily.length - 1].day.slice(0, 7) : new Date().toISOString().slice(0, 7);
  renderCalendar(s, trades);

  // long vs short
  const lr = (side) => side.n ? `${side.n} trades · ${side.wins}W · ${fmtUsdSigned(side.pnl)}` : "none yet";
  $("an-sides").innerHTML = `
    ${kv("🟢 Long (BUY)", `<span class="up">${lr(s.long)}</span>`)}
    ${kv("🔴 Short (SELL)", `<span class="down">${lr(s.short)}</span>`)}
    ${kv("Session breakdown", `Single-session strategy — every trade is the <b>NY 09:30 ORB</b> session by design.`)}`;
}
function renderCalendar(s, trades) {
  const [y, m] = calMonth.split("-").map(Number);
  const first = new Date(Date.UTC(y, m - 1, 1));
  const startDow = first.getUTCDay();
  const daysIn = new Date(Date.UTC(y, m, 0)).getUTCDate();
  const byDay = new Map(s.daily.map((d) => [d.day, d.pnl]));
  const tradesByDay = new Map();
  (trades || []).forEach((t) => tradesByDay.set(t.day, (tradesByDay.get(t.day) || 0) + 1));
  const monthName = first.toLocaleString("en-US", { month: "long", year: "numeric", timeZone: "UTC" });
  let cells = "";
  for (let i = 0; i < startDow; i++) cells += `<div class="cal-cell blank"></div>`;
  for (let d = 1; d <= daysIn; d++) {
    const day = `${calMonth}-${String(d).padStart(2, "0")}`;
    const pnl = byDay.get(day);
    const cls = pnl == null ? "" : pnl > 0 ? "win" : "loss";
    const nt = tradesByDay.get(day);
    cells += `<div class="cal-cell ${cls}" title="${day}${pnl != null ? " · " + fmtUsdSigned(pnl) : ""}${nt ? " · " + nt + " trade" + (nt > 1 ? "s" : "") : ""}">
      <span class="cal-d">${d}</span>${pnl != null ? `<span class="cal-p">${pnl > 0 ? "+" : "−"}$${Math.abs(pnl).toFixed(0)}</span>` : ""}${nt ? `<span class="cal-n">${nt}T</span>` : ""}</div>`;
  }
  $("an-calendar").innerHTML = `
    <div class="cal-h">
      <button class="btn tiny" id="cal-prev">‹</button><b>${monthName}</b><button class="btn tiny" id="cal-next">›</button>
      <span class="dim small">green = profitable day · red = losing day</span>
    </div>
    <div class="cal-grid">
      ${["S", "M", "T", "W", "T", "F", "S"].map((d) => `<div class="cal-dow">${d}</div>`).join("")}
      ${cells}
    </div>`;
  $("cal-prev").onclick = () => { calMonth = shiftMonth(calMonth, -1); renderCalendar(s); };
  $("cal-next").onclick = () => { calMonth = shiftMonth(calMonth, 1); renderCalendar(s); };
}
function shiftMonth(ym, d) {
  let [y, m] = ym.split("-").map(Number);
  m += d;
  if (m < 1) { m = 12; y--; } if (m > 12) { m = 1; y++; }
  return `${y}-${String(m).padStart(2, "0")}`;
}

/* ============================== SETTINGS ============================== */
function renderSettings() {
  const st = store.state;
  if (st) {
    const c = st.config || {};
    $("set-config").innerHTML = `
      ${kv("Base equity", fmtUsd(c.equity ?? st.equity, 0))}
      ${kv("Risk per trade", ((+c.risk_pct || 0.01) * 100).toFixed(1) + "% of equity")}
      ${kv("Spread cost", "$" + (+c.spread || 0.45).toFixed(2) + " per oz (round trip)")}
      ${kv("Commission", "$" + (+c.commission_oz || 0.06).toFixed(2) + " per oz")}
      ${kv("Leverage cap", "1:" + (c.leverage ?? 15) + " (margin ≤ 90%)")}
      ${kv("Strategy", "NY 09:30 ORB · confirm_cont · 1:3 RR · 30-min order life")}
      <div class="banner-inline gold">These values live in the engine (<code>gt_config</code>). The UI never overrides strategy parameters.</div>
      <details class="sql"><summary>How to change (Supabase SQL editor)</summary><pre>update gt_config set
  base_equity = 5000,     -- account base
  risk_pct   = 0.01,      -- 1% of equity per trade
  spread     = 0.45,      -- $/oz round-trip spread cost
  commission_oz = 0.06,   -- $/oz commission
  leverage   = 15
where id = 1;</pre>
      <span class="dim small">Takes effect on the next engine tick (every 60 s).</span></details>`;
    $("set-telegram").innerHTML = `
      ${kv("Status", st.telegram ? `<span class="ok-text">Connected — pushes active</span>` : `<span class="warn-text">Not configured</span>`)}
      ${kv("Alerts pushed", `SIGNAL · FILLED · EXIT (engine-side, every trade event)`)}
      <p class="dim small">To enable: create a bot via <b>@BotFather</b> → copy the token → message the bot once → then add
      <code>GOLD_TELEGRAM_TOKEN</code> and <code>GOLD_TELEGRAM_CHAT_ID</code> as Supabase Edge Function secrets. The in-app
      notification center below the 🔔 icon mirrors every alert regardless.</p>`;
    const age = store.lastOk.state ? fmtAge(Date.now() - store.lastOk.state) : "—";
    $("set-conn").innerHTML = `
      ${kv("Market data feed", `<span class="ok-text">${esc(st.feed_name)}</span>`)}
      ${kv("Feed health", st.feed_ok ? `<span class="ok-text">OK</span>` : `<span class="bad-text">Degraded</span>`)}
      ${kv("Last engine tick", age)}
      ${kv("Scheduler", `pg_cron · every 60 s → <code>/functions/v1/gold-orb-tick?action=tick</code>`)}
      ${kv("State API", store.errs.state ? `<span class="bad-text">error: ${esc(store.errs.state)}</span>` : `<span class="ok-text">200 OK</span>`)}
      ${kv("Candles API", store.errs.candles ? `<span class="bad-text">error: ${esc(store.errs.candles)}</span>` : `<span class="ok-text">200 OK</span>`)}
      ${kv("Trades API", store.errs.trades ? `<span class="bad-text">error: ${esc(store.errs.trades)}</span>` : `<span class="ok-text">200 OK</span>`)}
      <button class="btn" id="set-tick">Run engine tick now</button>
      <span class="dim small" id="tick-result"></span>`;
    const tk = $("set-tick");
    if (tk && !tk.dataset.bound) {
      tk.dataset.bound = "1";
      tk.onclick = async () => {
        tk.disabled = true; tk.textContent = "Running…";
        const r = await runEngineTick();
        tk.disabled = false; tk.textContent = "Run engine tick now";
        $("tick-result").textContent = r && r.ok !== false ? `done · state: ${r.state ?? "—"}${r.new_events?.length ? " · new: " + r.new_events.join(", ") : ""}` : `failed: ${r?.error || "unknown"}`;
        toast(r && r.ok !== false ? "green" : "red", "Engine tick", $("tick-result").textContent);
      };
    }
  }
  // prefs
  const sel = $("pref-poll"), tog = $("pref-toast");
  if (sel && !sel.dataset.bound) {
    sel.dataset.bound = "1"; tog.dataset.bound = "1";
    sel.value = String(prefs.pollMs);
    tog.checked = !!prefs.toasts;
    sel.onchange = () => { prefs.pollMs = +sel.value; savePrefs(); toast("blue", "Saved", "Refresh interval: " + sel.value + " ms (applies on reload)."); };
    tog.onchange = () => { prefs.toasts = tog.checked; savePrefs(); };
  }
}
