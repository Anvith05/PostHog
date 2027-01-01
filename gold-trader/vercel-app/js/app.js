/* =====================================================================
   app.js — data store + polling + router + nav + notifications.
   Reads ONLY the existing backend endpoints (via the Vercel rewrites):
     /api/state    /api/trades    /api/candles?n=320    /api/tick
   No strategy logic lives here — everything is display/transport.
   ===================================================================== */
import {
  nyParts, sessionStatus, nextOpenCountdown, istFromNyMinute, hhmm,
  fmtUsdSigned, fmtPx, fmtPct, fmtAge,
} from "./lib.js";
import { renderActivePage } from "./pages.js";
import { PREVIEW } from "./preview-data.js";

export const store = {
  state: null, trades: [], candles: [],
  errs: {}, lastOk: { state: 0, trades: 0, candles: 0 },
  bootedAt: Date.now(), firstPaintDone: false,
  replay: false, replayHold: false, // replay = recorded real session shown instead of live
};

/* ----------------------------- persistence ----------------------------- */
const LS = {
  get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} },
};
export const prefs = LS.get("g-orb-prefs", { pollMs: 15000, toasts: true, chartTf: 1 });
export const savePrefs = () => LS.set("g-orb-prefs", prefs);

/* ------------------------------- fetching ------------------------------ */
async function getJson(url, timeoutMs = 12000) {
  const ac = new AbortController();
  const t = setTimeout(() => ac.abort(), timeoutMs);
  try {
    const r = await fetch(url, { signal: ac.signal, cache: "no-store" });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return await r.json();
  } finally { clearTimeout(t); }
}

function emit(topic) {
  document.dispatchEvent(new CustomEvent("data:" + topic));
  renderActivePage(topic);
  connRefresh();
}

async function poll(topic, url, force = false) {
  const now = Date.now();
  if (!force && now - store.lastOk[topic] < prefs.pollMs * 0.8) return;
  if (store.replayHold) return; // user pinned the replay session — don't overwrite it
  try {
    const data = await getJson(url);
    store.lastOk[topic] = now;
    delete store.errs[topic];
    if (topic === "state") {
      store.live = data; // always track the live engine even while viewing replay
      if (store.replay && !liveIsEmpty(data)) { switchToLive(); return; }      // live day became interesting → switch back
      if (!store.replay && !store.forceLive && liveIsEmpty(data)) { seedReplay(false); return; } // quiet/holiday live → show recorded session
      if (!liveIsEmpty(data)) store.forceLive = false;
    }
    if (store.replay) { connRefresh(); store.firstPaintDone = true; return; }  // replay view: don't overwrite display data
    if (topic === "candles") {
      const sig = data.length ? `${data.length}|${data[data.length - 1].minute}|${data[data.length - 1].close}` : "0";
      if (sig !== store._csig) { store.candles = data; store._csig = sig; emit("candles"); }
    } else {
      const sig = JSON.stringify(data);
      const changed = sig !== store["_sig_" + topic];
      store[topic] = data;
      if (changed || !store.firstPaintDone) { store["_sig_" + topic] = sig; emit(topic); }
    }
    store.lastOk[topic] = now;
    delete store.errs[topic];
    store.firstPaintDone = true;
  } catch (e) {
    store.errs[topic] = String(e.message || e);
    // Live engine unreachable (e.g. static preview, edge down) — fall back to the
    // recorded REAL session replay instead of an empty dashboard.
    if (!store.lastOk[topic] && PREVIEW && !store.replaySeeded) seedReplay(false);
    connRefresh();
  }
}

/* ------------------------- replay (real session) ------------------------ */
/* Loads the recorded 2026-12-23 session (real PAXG/USDT candles evaluated
   by the exact engine rules). Used as automatic fallback when the live day
   is quiet (pre-open / holiday / booting) or the API is unreachable, and
   via the explicit Workspace replay control. */
function liveIsEmpty(st) {
  return !!st && (st.state === "PRE_OPEN" || st.state === "BOOTING" || st.state == null)
    && !(st.events || []).length;
}
function switchToLive() {
  store.replay = false; store.replayHold = false; store.replaySeeded = false;
  store.state = null; store.trades = []; store.candles = [];
  delete store._sig_state; delete store._sig_trades; store._csig = null;
  pollAll(true);
}
export function seedReplay(hold) {
  if (!PREVIEW || !PREVIEW.state) return;
  store.replay = true; store.replayHold = !!hold; store.replaySeeded = true;
  store.state = PREVIEW.state; store.trades = PREVIEW.trades; store.candles = PREVIEW.candles;
  delete store._sig_state; delete store._sig_trades; store._csig = null;
  delete store.errs.state; delete store.errs.trades; delete store.errs.candles;
  store.firstPaintDone = true;
  emit("candles"); emit("state"); emit("trades");
}
export function replayActive() { return !!store.replay; }
export function toggleReplay() {
  if (store.replay) { store.forceLive = true; switchToLive(); }
  else seedReplay(true);
  return store.replay;
}
export function replayDay() { return PREVIEW ? PREVIEW.day : null; }
export function liveState() { return store.live || null; }

export function pollAll(force = false) {
  poll("state", "/api/state", force);
  poll("candles", "/api/candles?n=320", force);
  poll("trades", "/api/trades", force);
}
export async function runEngineTick() {
  try {
    const r = await getJson("/api/tick", 20000);
    await poll("state", "/api/state", true);
    await poll("trades", "/api/trades", true);
    return r;
  } catch (e) { return { ok: false, error: String(e.message || e) }; }
}

/* --------------------------- connection banner -------------------------- */
export function connState() {
  const errs = Object.keys(store.errs);
  const lastTs = Math.max(store.lastOk.state, store.lastOk.candles, store.lastOk.trades);
  const age = lastTs ? Date.now() - lastTs : null;
  if (store.replay) {
    const lv = store.live;
    const liveTxt = lv
      ? `live now: ${lv.state}${(lv.events || []).length ? "" : " · quiet session"}`
      : "connecting to live engine…";
    return {
      cls: "warn", replay: true,
      text: `Viewing last traded session ${PREVIEW.day} — real recorded data, engine-evaluated · ${liveTxt}`,
    };
  }
  if (errs.length && !lastTs) return { cls: "err", text: "Connecting to engine…" };
  if (errs.length) return { cls: "err", text: `Data connection issue (${errs.join(", ")}) — retrying… last update ${fmtAge(Date.now() - lastTs)}` };
  if (age != null && age > 240000) return { cls: "warn", text: `Engine quiet — last update ${fmtAge(age)} (cron runs every 60s)` };
  if (!store.firstPaintDone) return { cls: "wait", text: "Loading live data…" };
  return null;
}
function connRefresh() {
  const bar = document.getElementById("connbar");
  const st = connState();
  if (!bar) return;
  if (st) {
    bar.className = "connbar " + st.cls;
    bar.innerHTML = `<span class="conn-dot"></span><span class="conn-txt">${st.text}</span>` +
      (st.replay ? `<button class="btn tiny conn-btn" id="conn-live">View live</button>` : "");
    bar.classList.remove("hidden");
    const btn = document.getElementById("conn-live");
    if (btn) btn.onclick = () => { toggleReplay(); };
  } else bar.classList.add("hidden");
  // nav conn dot
  const dot = document.getElementById("nav-conn");
  if (dot) { dot.className = "dot " + (st ? (st.cls === "err" ? "err" : st.cls === "warn" ? "warn" : "idle") : "live"); }
}

/* ------------------------------- clocks -------------------------------- */
function tickClocks() {
  const now = Date.now();
  const { minute, off, day } = nyParts(now);
  const istMin = Math.floor((new Date(now).getUTCHours() * 60 + new Date(now).getUTCMinutes() + 330) % 1440);
  const secs = new Date(now).getUTCSeconds();
  const nyEl = document.getElementById("clock-ny");
  const istEl = document.getElementById("clock-ist");
  if (nyEl) nyEl.textContent = `${hhmm(minute)}:${pad2(secs)}`;
  if (istEl) istEl.textContent = `${hhmm(istMin)}:${pad2(secs)}`;
  // price + change
  const st = store.state;
  const pxEl = document.getElementById("nav-price");
  const chgEl = document.getElementById("nav-chg");
  if (pxEl && st && st.spot != null) pxEl.textContent = fmtPx(st.spot);
  if (chgEl) {
    const cs = store.candles;
    const todayCs = cs.filter((c) => c.day === day);
    const baseArr = todayCs.length >= 2 ? todayCs : cs;
    if (baseArr.length >= 2 && st.spot != null) {
      const first = baseArr[0].open;
      const pct = ((st.spot - first) / first) * 100;
      chgEl.textContent = fmtPct(pct);
      chgEl.className = "chg " + (pct >= 0 ? "up" : "down");
      chgEl.title = `vs window open ${fmtPx(first)} (${todayCs.length >= 2 ? "today" : "chart window"})`;
    }
  }
  // session chip + countdown
  const sess = sessionStatus(now);
  const sessEl = document.getElementById("nav-session");
  if (sessEl) {
    sessEl.className = "chip sess " + (sess.live ? "live" : "off");
    sessEl.innerHTML = `<span class="dot ${sess.live ? "live" : "idle"}"></span>${sess.code === "LIVE" ? "LIVE" : sess.code === "OPEN" ? "OPEN" : sess.code === "BREAK" ? "BREAK" : "CLOSED"}`;
  }
  const cdEl = document.getElementById("nav-countdown");
  if (cdEl) {
    const ms = nextOpenCountdown(now);
    if (sess.live) cdEl.textContent = "open range done";
    else if (ms != null) {
      const h = Math.floor(ms / 3600e3), m = Math.floor((ms % 3600e3) / 60e3), s = Math.floor((ms % 60e3) / 1000);
      cdEl.textContent = `ORB in ${h > 0 ? h + "h " : ""}${m}m ${s}s`;
    }
  }
  connRefresh();
}
const pad2 = (n) => String(n).padStart(2, "0");

/* --------------------------- notifications ----------------------------- */
const NOTIF_TYPES = {
  RANGE_SET: { icon: "📏", cls: "gold", label: "ORB range completed" },
  SIGNAL_ORDER_PLACED: { icon: "🎯", cls: "gold", label: "Breakout signal — order placed" },
  ENTRY_FILLED: { icon: "⚡", cls: "blue", label: "Entry triggered" },
  EXIT: { icon: "✅", cls: "green", label: "Position closed" },
  FILTER_FAIL: { icon: "⛔", cls: "dim", label: "Range filter failed — no trade" },
  DAY_SKIPPED_BOTH_BREAK: { icon: "⛔", cls: "dim", label: "Both sides broke — no trade" },
  ORDER_EXPIRED_UNFILLED: { icon: "⌛", cls: "dim", label: "Order expired unfilled" },
  ORDER_CANCELLED_OPPOSITE_BREAK: { icon: "↩️", cls: "dim", label: "Order cancelled (opposite break)" },
  ORDER_REJECTED_NOISE_R: { icon: "📉", cls: "dim", label: "Signal rejected (noise risk)" },
  DAY_DEAD_OPPOSITE_BREAK: { icon: "💀", cls: "dim", label: "Day dead — opposite break" },
};
function notifItems() {
  const st = store.state;
  if (!st) return [];
  const items = (st.events || []).map((e) => ({
    id: `${st.virtual_day}:${e.minute}:${e.type}`,
    when: `${hhmm(e.minute)} NY · ${e.ist || istFromNyMinute(e.minute, nyParts(Date.now()).off)} IST`,
    day: st.virtual_day,
    ...describeEvent(e),
  }));
  if (!st.telegram) items.unshift({ id: "sys:tg", when: "system", cls: "warn", icon: "🔕", text: "Telegram alerts are OFF — add GOLD_TELEGRAM_TOKEN / CHAT_ID edge secrets to enable pushes." });
  return items;
}
function describeEvent(e) {
  const t = NOTIF_TYPES[e.type] || { icon: "•", cls: "dim", label: e.type.replaceAll("_", " ").toLowerCase() };
  const p = e.payload || {};
  let text = t.label;
  if (e.type === "RANGE_SET") text = `ORB range completed — ${fmtPx(p.range_low)} → ${fmtPx(p.range_high)} ($${p.height} tall)`;
  if (e.type === "SIGNAL_ORDER_PLACED") text = `${p.side === "BUY" ? "🟢 Bullish" : "🔴 Bearish"} breakout confirmed — ${p.side} stop-order @ ${fmtPx(p.order)}, SL ${fmtPx(p.stop)}, TP ${fmtPx(p.target)}`;
  if (e.type === "ENTRY_FILLED") text = `Entry filled — ${p.side} @ ${fmtPx(p.entry)} (${p.oz} oz)`;
  if (e.type === "EXIT") text = `${p.reason === "stop" ? "🛑 Stop loss hit" : p.reason === "target" ? "🎯 Take profit hit" : "⏱ Session close exit"} — ${fmtUsdSigned(p.pnl_usd)} (${p.pnl_R > 0 ? "+" : ""}${p.pnl_R}R)`;
  return { cls: t.cls, icon: t.icon, text };
}
function unreadCount() {
  const read = new Set(LS.get("g-orb-read", []));
  return notifItems().filter((n) => !read.has(n.id)).length;
}
export function refreshNotifBadge() {
  const b = document.getElementById("notif-badge");
  if (!b) return;
  const n = unreadCount();
  b.textContent = n > 9 ? "9+" : n;
  b.classList.toggle("hidden", n === 0);
}
function renderNotifPanel() {
  const panel = document.getElementById("notif-panel");
  if (!panel) return;
  const read = new Set(LS.get("g-orb-read", []));
  const items = notifItems();
  panel.innerHTML = `
    <div class="notif-h">
      <span>Notifications</span>
      <button class="btn tiny" id="notif-read">Mark all read</button>
    </div>
    <div class="notif-list">${items.length ? items.map((n) => `
      <div class="notif-item ${n.cls} ${read.has(n.id) ? "seen" : ""}" data-id="${n.id}">
        <span class="notif-ic">${n.icon}</span>
        <div><div class="notif-txt">${n.text}</div><div class="notif-when">${n.when}</div></div>
      </div>`).join("") : `<div class="empty small">No notifications yet — signals will appear here in real time.</div>`}
    </div>`;
  panel.querySelector("#notif-read").onclick = () => {
    LS.set("g-orb-read", items.map((n) => n.id));
    refreshNotifBadge(); renderNotifPanel();
  };
}
export function toast(kind, title, body) {
  if (!prefs.toasts) return;
  const box = document.getElementById("toasts");
  if (!box) return;
  const el = document.createElement("div");
  el.className = "toast " + kind;
  el.innerHTML = `<div class="toast-t">${title}</div><div class="toast-b">${body}</div>`;
  box.appendChild(el);
  setTimeout(() => el.classList.add("show"), 20);
  setTimeout(() => { el.classList.remove("show"); setTimeout(() => el.remove(), 300); }, 6500);
  el.onclick = () => { el.classList.remove("show"); setTimeout(() => el.remove(), 300); };
}
let _seenEvents = new Set();
let _primed = false;
function detectNewEvents() {
  const st = store.state;
  if (!st) return;
  const ids = new Set((st.events || []).map((e) => `${st.virtual_day}:${e.minute}:${e.type}`));
  if (!_primed) { _primed = true; _seenEvents = ids; return; } // no toasts for history on load
  for (const e of st.events || []) {
    const id = `${st.virtual_day}:${e.minute}:${e.type}`;
    if (_seenEvents.has(id)) continue;
    _seenEvents.add(id);
    const d = describeEvent(e);
    if (["SIGNAL_ORDER_PLACED", "ENTRY_FILLED", "EXIT"].includes(e.type)) {
      toast(d.cls, d.icon + " " + (e.type === "SIGNAL_ORDER_PLACED" ? "New signal" : e.type === "ENTRY_FILLED" ? "Order filled" : "Position closed"), d.text);
      refreshNotifBadge();
    }
  }
}

/* -------------------------------- router ------------------------------- */
export const PAGES = ["overview", "workspace", "history", "analytics", "settings"];
function currentRoute() {
  const h = location.hash.replace("#", "");
  return PAGES.includes(h) ? h : "overview";
}
function applyRoute() {
  const page = currentRoute();
  document.querySelectorAll(".page").forEach((p) => p.classList.toggle("active", p.id === "page-" + page));
  document.querySelectorAll(".nav-link").forEach((a) => {
    const on = a.getAttribute("href") === "#" + page;
    a.classList.toggle("on", on);
    a.setAttribute("aria-current", on ? "page" : "false");
  });
  renderActivePage(null, page);
  window.scrollTo({ top: 0 });
}
export function goto(page) { location.hash = page; }

/* --------------------------------- boot -------------------------------- */
function boot() {
  document.getElementById("year")?.append(new Date().getFullYear());
  // nav
  window.addEventListener("hashchange", applyRoute);
  applyRoute();
  // notif panel
  const bell = document.getElementById("notif-btn");
  const panel = document.getElementById("notif-panel");
  bell?.addEventListener("click", (e) => {
    e.stopPropagation();
    panel.classList.toggle("open");
    if (panel.classList.contains("open")) { renderNotifPanel(); refreshNotifBadge(); }
  });
  document.addEventListener("click", (e) => {
    if (panel && !panel.contains(e.target) && e.target !== bell) panel.classList.remove("open");
  });
  // settings prefs wiring (delegated — settings page binds specifics too)
  document.addEventListener("keydown", (e) => {
    if (e.altKey && e.key >= "1" && e.key <= "5") { goto(PAGES[+e.key - 1]); e.preventDefault(); }
    if (e.key === "Escape") { document.getElementById("modal")?.classList.remove("open"); panel?.classList.remove("open"); }
  });
  // cached state for instant paint
  const cached = LS.get("g-orb-state", null);
  if (cached && cached.state) {
    store.state = cached.state; store.trades = cached.trades || []; store.candles = cached.candles || [];
    emit("candles");
  }
  pollAll(true);
  setInterval(() => pollAll(), Math.max(10, prefs.pollMs));
  setInterval(tickClocks, 1000); tickClocks();
  setInterval(() => { if (store.state) LS.set("g-orb-state", { state: store.state, trades: store.trades, candles: store.candles, ts: Date.now() }); }, 20000);
  document.addEventListener("data:state", detectNewEvents);
  document.addEventListener("data:state", refreshNotifBadge);
  setInterval(refreshNotifBadge, 30000);
}
document.addEventListener("DOMContentLoaded", boot);
