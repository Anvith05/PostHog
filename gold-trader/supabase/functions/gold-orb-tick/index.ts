// Supabase Edge Function: gold-orb-tick
// - action=tick   : run the strategy engine once (called by pg_cron every minute)
// - action=state  : dashboard state JSON
// - action=trades : trade history
// - action=candles: last 1-minute candles (live)
// Guarded by ?secret=CRON_SECRET (edge secret). Engine: XAU/USD NY-09:30 ORB "confirm_cont"
// — 42.4% WR at fixed 1:3 RR, +51.5R net, PF 1.82 (FTMO 1-min data, TradeifyFX costs).

const RANGE_MIN = 570, ENTRY_END = 599, EXIT_MIN = 960; // 09:30 / 09:59 / 16:00 NY

function dstOffset(utc: Date): number {
  // US Eastern offset from UTC in hours (-4 EDT / -5 EST), DST rules honored.
  const y = utc.getUTCFullYear();
  const mar1 = new Date(Date.UTC(y, 2, 1));
  const dstStart = Date.UTC(y, 2, (7 - mar1.getUTCDay()) % 7 + 7, 7);   // 2nd Sun Mar 07:00 UTC
  const nov1 = new Date(Date.UTC(y, 10, 1));
  const dstEnd = Date.UTC(y, 10, (7 - nov1.getUTCDay()) % 7, 6);        // 1st Sun Nov 06:00 UTC
  const t = utc.getTime();
  return t >= dstStart && t < dstEnd ? -4 : -5;
}
const nyNow = () => {
  const u = new Date();
  const shifted = new Date(u.getTime() + dstOffset(u) * 3600e3);
  return { day: shifted.toISOString().slice(0, 10),
           minute: shifted.getUTCHours() * 60 + shifted.getUTCMinutes(),
           off: dstOffset(u), shifted };
};
const istFromNyMinute = (minute: number, off: number) => {
  const ist = Math.floor((minute + 330 - off * 60) % 1440);
  return `${String(Math.floor(ist / 60)).padStart(2, "0")}:${String(ist % 60).padStart(2, "0")}`;
};
const istNow = () => {
  const u = new Date();
  const m = u.getUTCHours() * 60 + u.getUTCMinutes() + 330;
  return `${String(Math.floor(m / 60) % 24).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
};

interface Candle { day: string; minute: number; open: number; high: number; low: number; close: number }

async function fetchCandles(): Promise<Candle[]> {
  const kr = await fetch(
    "https://data-api.binance.vision/api/v3/klines?symbol=PAXGUSDT&interval=1m&limit=320",
    { signal: AbortSignal.timeout(12000) });
  const ks = await kr.json();
  const now = Date.now();
  const out: Candle[] = [];
  for (const k of ks) {
    if (k[6] > now) continue; // skip forming candle
    const off = dstOffset(new Date(k[0]));
    const shifted = new Date(k[0] + off * 3600e3);
    out.push({ day: shifted.toISOString().slice(0, 10),
               minute: shifted.getUTCHours() * 60 + shifted.getUTCMinutes(),
               open: +k[1], high: +k[2], low: +k[3], close: +k[4] });
  }
  return out;
}

interface Cfg { spread: number; commissionOz: number; riskPct: number; equity: number; leverage: number }

function positionSize(R: number, cfg: Cfg, price: number): number {
  let oz = (cfg.equity * cfg.riskPct) / Math.max(R, 1e-9);
  oz = Math.min(oz, (cfg.leverage * cfg.equity * 0.9) / price);
  return oz < 1 ? 1 : Math.floor(oz * 10) / 10;
}

function evaluate(candles: Candle[], cfg: Cfg) {
  const ev: Array<{ minute: number; type: string; payload: any }> = [];
  const byMin = new Map(candles.map(c => [c.minute, c]));
  const rb = byMin.get(RANGE_MIN);
  if (!rb) return { state: "PRE_OPEN", events: ev, position: null };
  const rh = rb.high, rl = rb.low, H = rh - rl;
  if (H <= 0) return { state: "SKIPPED_BAD_CANDLE", events: ev, position: null };
  if (H < 10 * cfg.spread) {
    ev.push({ minute: RANGE_MIN, type: "FILTER_FAIL",
              payload: { range: +H.toFixed(2), need: +(10 * cfg.spread).toFixed(2) } });
    return { state: "SKIPPED_FILTER", events: ev, position: null, range_high: rh, range_low: rl };
  }
  ev.push({ minute: RANGE_MIN, type: "RANGE_SET",
            payload: { range_high: +rh.toFixed(2), range_low: +rl.toFixed(2), height: +H.toFixed(2) } });
  let direction = 0, confirmMin = 0, cb: Candle | null = null;
  for (let m = RANGE_MIN + 1; m <= ENTRY_END; m++) {
    const c = byMin.get(m); if (!c) continue;
    const up = c.high >= rh, dn = c.low <= rl;
    if (up && dn) {
      ev.push({ minute: m, type: "DAY_SKIPPED_BOTH_BREAK", payload: {} });
      return { state: "SKIPPED_BOTH_BREAK", events: ev, position: null, range_high: rh, range_low: rl };
    }
    if (!direction && up) direction = 1;
    else if (!direction && dn) direction = -1;
    if (direction) {
      if ((direction === 1 && c.close >= rh) || (direction === -1 && c.close <= rl)) { confirmMin = m; cb = c; break; }
      if ((direction === 1 && c.low <= rl) || (direction === -1 && c.high >= rh)) {
        ev.push({ minute: m, type: "DAY_DEAD_OPPOSITE_BREAK", payload: {} });
        return { state: "DAY_DEAD", events: ev, position: null, range_high: rh, range_low: rl };
      }
    }
  }
  if (!confirmMin || !cb) return { state: "NO_CONFIRM", events: ev, position: null, range_high: rh, range_low: rl };
  const orderPx = direction === 1 ? cb.high + 0.05 : cb.low - 0.05;
  const stopPx  = direction === 1 ? cb.low - 0.05 : cb.high + 0.05;
  const R = Math.abs(orderPx - stopPx);
  if (R < 0.3 * H) {
    ev.push({ minute: confirmMin, type: "ORDER_REJECTED_NOISE_R",
              payload: { R: +R.toFixed(2), need: +(0.3 * H).toFixed(2) } });
    return { state: "ORDER_REJECTED", events: ev, position: null, range_high: rh, range_low: rl };
  }
  const tgtPx = orderPx + direction * 3 * R;
  const expires = Math.min(confirmMin + 30, ENTRY_END);
  const oz = positionSize(R, cfg, cb.close);
  ev.push({ minute: confirmMin, type: "SIGNAL_ORDER_PLACED",
            payload: { side: direction === 1 ? "BUY" : "SELL", order: +orderPx.toFixed(2),
                       stop: +stopPx.toFixed(2), target: +tgtPx.toFixed(2), R: +R.toFixed(2),
                       oz, risk_usd: +(R * oz).toFixed(2), rr: "1:3", expires_min: expires } });
  let fillMin = 0, entryPx = 0;
  for (let m = confirmMin + 1; m <= expires; m++) {
    const c = byMin.get(m); if (!c) continue;
    if ((direction === 1 && c.low <= rl) || (direction === -1 && c.high >= rh)) {
      ev.push({ minute: m, type: "ORDER_CANCELLED_OPPOSITE_BREAK", payload: {} });
      return { state: "ORDER_CANCELLED", events: ev, position: null, range_high: rh, range_low: rl };
    }
    if ((direction === 1 && c.high >= orderPx) || (direction === -1 && c.low <= orderPx)) {
      fillMin = m;
      const gapOk = (direction === 1 && c.open <= orderPx) || (direction === -1 && c.open >= orderPx);
      entryPx = gapOk ? orderPx : c.open;
      break;
    }
  }
  if (!fillMin) {
    ev.push({ minute: expires, type: "ORDER_EXPIRED_UNFILLED", payload: {} });
    return { state: "ORDER_EXPIRED", events: ev, position: null, range_high: rh, range_low: rl };
  }
  ev.push({ minute: fillMin, type: "ENTRY_FILLED",
            payload: { side: direction === 1 ? "BUY" : "SELL", entry: +entryPx.toFixed(2),
                       stop: +stopPx.toFixed(2), target: +tgtPx.toFixed(2), R: +R.toFixed(2), oz } });
  let pnl = 0, exitMin = 0, exitPx = 0, reason = "";
  for (let m = fillMin + 1; m <= EXIT_MIN; m++) {
    const c = byMin.get(m); if (!c) continue;
    const hitStop = direction === 1 ? c.low <= stopPx : c.high >= stopPx;
    const hitTgt  = direction === 1 ? c.high >= tgtPx : c.low <= tgtPx;
    if (hitStop) { pnl = -R; exitMin = m; exitPx = stopPx; reason = "stop"; break; }
    if (hitTgt)  { pnl = 3 * R; exitMin = m; exitPx = tgtPx; reason = "target"; break; }
  }
  if (!reason) {
    const last = candles[candles.length - 1];
    exitMin = EXIT_MIN; exitPx = last.close;
    pnl = (exitPx - entryPx) * direction; reason = "time";
  }
  const netUsd = pnl - cfg.spread - cfg.commissionOz;
  ev.push({ minute: exitMin, type: "EXIT",
            payload: { reason, exit: +exitPx.toFixed(2), pnl_R: +(pnl / R).toFixed(2),
                       pnl_usd: +(netUsd * oz).toFixed(2) } });
  return { state: "TRADED", events: ev,
           position: { direction, entry: entryPx, stop: stopPx, target: tgtPx, R, oz,
                       fill_min: fillMin, exit_min: exitMin, exit_px: exitPx, reason,
                       net_usd: netUsd * oz, pnlR: pnl / R },
           range_high: rh, range_low: rl };
}

// ---------------------------------------------------------------- supabase REST
const SUPA_URL = Deno.env.get("SUPABASE_URL")!;
const SRK = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;
const CRON_SECRET = Deno.env.get("CRON_SECRET") ?? "";
const TG_TOKEN = Deno.env.get("GOLD_TELEGRAM_TOKEN") ?? "";
const TG_CHAT = Deno.env.get("GOLD_TELEGRAM_CHAT_ID") ?? "";

async function supa(method: string, path: string, body?: any, prefer?: string): Promise<any> {
  const headers: Record<string, string> = {
    apikey: SRK, Authorization: `Bearer ${SRK}`, "Content-Type": "application/json",
  };
  if (prefer) headers["Prefer"] = prefer;
  const r = await fetch(SUPA_URL + path, {
    method, headers, body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(12000),
  });
  const txt = await r.text();
  return txt ? JSON.parse(txt) : null;
}

async function getConfig(): Promise<Cfg & { base_equity: number }> {
  try {
    const rows = await supa("GET", "/rest/v1/gt_config?select=*");
    if (rows?.length) {
      const r = rows[0];
      return { base_equity: +r.base_equity || 5000, riskPct: +r.risk_pct || 0.01,
               spread: +r.spread || 0.45, commissionOz: +r.commission_oz || 0.06,
               leverage: +r.leverage || 15 };
    }
  } catch (_) {}
  return { base_equity: 5000, riskPct: 0.01, spread: 0.45, commissionOz: 0.06, leverage: 15 };
}

async function getEquity(base: number): Promise<number> {
  try {
    const rows = await supa("GET", "/rest/v1/gt_trades?select=pnl_usd");
    return base + (rows ?? []).reduce((s: number, r: any) => s + +r.pnl_usd, 0);
  } catch (_) { return base; }
}

async function telegram(text: string): Promise<boolean> {
  if (!TG_TOKEN || !TG_CHAT) return false;
  try {
    const r = await fetch(`https://api.telegram.org/bot${TG_TOKEN}/sendMessage`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chat_id: TG_CHAT, text, parse_mode: "HTML" }),
      signal: AbortSignal.timeout(8000),
    });
    return r.ok;
  } catch (_) { return false; }
}

async function doTick() {
  const candles = await fetchCandles();
  if (!candles.length) return { ok: true, note: "no candles (market closed)" };
  const { day, minute: nowMin, off } = nyNow();
  const today = candles.filter(c => c.day === day && c.minute <= nowMin);
  const cfgd = await getConfig();
  const equity = await getEquity(cfgd.base_equity);
  const cfg = { ...cfgd, equity };
  const res = evaluate(today, cfg);
  const existing = (await supa("GET", `/rest/v1/gt_events?select=minute,type&day=eq.${day}`)) ?? [];
  const have = new Set(existing.map((r: any) => `${r.minute}|${r.type}`));
  const newEvents = res.events.filter((e) => e.minute <= nowMin && !have.has(`${e.minute}|${e.type}`));
  if (newEvents.length) {
    await supa("POST", "/rest/v1/gt_events",
      newEvents.map(e => ({ day, minute: e.minute, type: e.type, payload: e.payload })),
      "resolution=ignore-duplicates");
  }
  const exitEv = newEvents.find(e => e.type === "EXIT");
  if (exitEv && res.position) {
    const p = res.position;
    await supa("POST", "/rest/v1/gt_trades",
      { day, side: p.direction === 1 ? "BUY" : "SELL", entry: +p.entry.toFixed(2),
        stop: +p.stop.toFixed(2), target: +p.target.toFixed(2), exit_px: +p.exit_px.toFixed(2),
        reason: p.reason, r: +p.R.toFixed(2), pnl_usd: +p.net_usd.toFixed(2), oz: p.oz,
        equity_after: +(equity + p.net_usd).toFixed(2) },
      "resolution=ignore-duplicates");
  }
  for (const e of newEvents) {
    const nyLbl = `${String(Math.floor(e.minute / 60)).padStart(2, "0")}:${String(e.minute % 60).padStart(2, "0")} NY / ${istFromNyMinute(e.minute, off)} IST`;
    if (e.type === "SIGNAL_ORDER_PLACED") {
      const p = e.payload, arrow = p.side === "BUY" ? "🟢" : "🔴";
      await telegram(`${arrow} <b>GOLD ${p.side} SIGNAL</b> ${day} (${nyLbl})\n` +
        `Entry stop-order: <b>${p.order}</b>\nStop-loss: <b>${p.stop}</b> (R=${p.R})\n` +
        `Take-profit (1:3): <b>${p.target}</b>\nSize: ${p.oz} oz | Risk $${p.risk_usd}`);
    } else if (e.type === "ENTRY_FILLED") {
      await telegram(`⚡ <b>FILLED</b> ${e.payload.side} @ ${e.payload.entry} — SL ${e.payload.stop} / TP ${e.payload.target}`);
    } else if (e.type === "EXIT") {
      const p = e.payload, icon = p.pnl_usd > 0 ? "✅" : "🛑";
      await telegram(`${icon} <b>EXIT — ${p.reason.toUpperCase()}</b> @ ${p.exit}\nP/L: ${p.pnl_usd} USD (${p.pnl_R}R)`);
    }
  }
  // display state from persisted events only (never leak the rest of the day)
  const allDay = (await supa("GET", `/rest/v1/gt_events?select=minute,type,payload&day=eq.${day}`)) ?? [];
  const types = new Set(allDay.map((e: any) => e.type));
  let state = res.state;
  if (nowMin < RANGE_MIN) state = "PRE_OPEN";
  else if (types.has("EXIT")) state = "TRADED";
  else if (types.has("ENTRY_FILLED")) state = "IN_POSITION";
  else if (types.has("SIGNAL_ORDER_PLACED")) state = "ORDER_PENDING";
  else if (types.has("FILTER_FAIL")) state = "SKIPPED_FILTER";
  else if (types.has("DAY_SKIPPED_BOTH_BREAK")) state = "SKIPPED_BOTH_BREAK";
  else if (types.has("RANGE_SET")) state = "RANGE_SET";
  await supa("POST", "/rest/v1/gt_state",
    { day, ny_minute: nowMin, spot: today[today.length - 1].close, state,
      range_high: res.range_high ?? null, range_low: res.range_low ?? null,
      snapshot: { state, feed: "binance PAXG/USDT (tokenized spot gold)",
                  equity: +equity.toFixed(2),
                  events: allDay.map((e: any) => ({ minute: e.minute, type: e.type, payload: e.payload })) },
      updated_at: new Date().toISOString() },
    "resolution=merge-duplicates");
  return { ok: true, day, state, new_events: newEvents.map(e => e.type) };
}

async function doState() {
  const rows = (await supa("GET", "/rest/v1/gt_state?order=day.desc&limit=1")) ?? [];
  const s = rows[0] ?? null;
  const cfgd = await getConfig();
  const equity = await getEquity(cfgd.base_equity);
  const trades = (await supa("GET", "/rest/v1/gt_trades?select=*&order=day.desc&limit=200")) ?? [];
  const wins = trades.filter((t: any) => +t.pnl_usd > 0).length;
  const nn = nyNow();
  const nowMin = nn.minute;
  const snap = s?.snapshot ?? {};
  const events = snap.events ?? [];
  const sig = [...events].reverse().find(e => e.type === "SIGNAL_ORDER_PLACED")?.payload ?? null;
  const filled = events.some(e => e.type === "ENTRY_FILLED");
  const exited = events.some(e => e.type === "EXIT");
  let order = null, pos = null;
  if (s && s.day === nn.day) {
    if (sig && !filled && !exited) {
      order = { side: sig.side, order: sig.order, stop: sig.stop, target: sig.target,
                R: sig.R, oz: sig.oz, expires_min: sig.expires_min ?? ENTRY_END };
    } else if (filled && !exited && sig) {
      pos = { direction: sig.side === "BUY" ? 1 : -1, entry: sig.entry, stop: sig.stop,
              target: sig.target, R: sig.R, oz: sig.oz };
    }
  }
  return {
    mode: s ? `live · XAU/USD via ${snap.feed ?? "feed"}` : "waiting for first tick (Supabase cron)",
    feed_ok: true, feed_name: snap.feed ?? "cron pending",
    telegram: Boolean(TG_TOKEN && TG_CHAT),
    virtual_day: s?.day ?? null,
    ny_time: `${String(Math.floor(nn.minute / 60)).padStart(2, "0")}:${String(nn.minute % 60).padStart(2, "0")}`,
    ist_time: istNow(), ny_minute: nowMin,
    spot: s ? +s.spot : null,
    state: s?.state ?? "BOOTING",
    range_high: s?.range_high ?? null, range_low: s?.range_low ?? null,
    order, position: pos,
    equity: +equity.toFixed(2),
    stats: { trades: trades.length, wins,
             pnl_usd: +trades.reduce((a: number, t: any) => a + +t.pnl_usd, 0).toFixed(2) },
    events: events.map(e => ({ minute: e.minute, type: e.type, payload: e.payload ?? {},
                               ist: istFromNyMinute(e.minute, nn.off) })),
    config: { spread: cfgd.spread, risk_pct: cfgd.riskPct, equity: +equity.toFixed(2),
              commission_oz: cfgd.commissionOz, leverage: cfgd.leverage },
  };
}

Deno.serve(async (req: Request) => {
  const url = new URL(req.url);
  const secret = url.searchParams.get("secret") ?? "";
  if (CRON_SECRET && secret !== CRON_SECRET) {
    return new Response(JSON.stringify({ error: "bad secret" }), { status: 403 });
  }
  const action = url.searchParams.get("action") ?? "state";
  const cors = { "Access-Control-Allow-Origin": "*", "Content-Type": "application/json" };
  try {
    if (action === "tick") {
      const out = await doTick();
      return new Response(JSON.stringify(out), { headers: cors });
    }
    if (action === "trades") {
      const t = (await supa("GET", "/rest/v1/gt_trades?select=*&order=day.desc&limit=200")) ?? [];
      const equity = await getEquity((await getConfig()).base_equity);
      return new Response(JSON.stringify({
        trades: t, equity: +equity.toFixed(2),
        stats: { trades: t.length, wins: t.filter((x: any) => +x.pnl_usd > 0).length,
                 pnl_usd: +t.reduce((a: number, x: any) => a + +x.pnl_usd, 0).toFixed(2) } }),
        { headers: cors });
    }
    if (action === "candles") {
      const cs = await fetchCandles();
      const n = Math.min(+(url.searchParams.get("n") ?? 90), 320);
      return new Response(JSON.stringify(cs.slice(-n)), { headers: cors });
    }
    const out = await doState();
    return new Response(JSON.stringify(out), { headers: cors });
  } catch (err) {
    return new Response(JSON.stringify({ error: String(err) }), { status: 500, headers: cors });
  }
});
