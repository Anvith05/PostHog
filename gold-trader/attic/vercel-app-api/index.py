"""Gold ORB Monitor — Vercel serverless backend.

Stateless strategy engine. Every call to /api/tick (driven by Supabase pg_cron every
minute, or any external cron) fetches real 1-minute candles, evaluates the exact
backtested strategy, persists events/signals/trades to Supabase Postgres and pushes
Telegram notifications. The dashboard reads /api/state.

Strategy: XAU/USD NY-09:30 ORB ("confirm_cont") — 42.4% WR at fixed 1:3 RR, +51.5R net,
PF 1.82 (FTMO 1-min data 2025-2026, TradeifyFX costs). See research/backtest-analysis-tradeifyfx.md.
"""
import json
import math
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

app = FastAPI(title="Gold ORB Monitor")

SUPA_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPA_KEY = os.environ.get("SUPABASE_KEY", "")
CRON_SECRET = os.environ.get("CRON_SECRET", "")
TG_TOKEN = os.environ.get("GOLD_TELEGRAM_TOKEN", "")
TG_CHAT = os.environ.get("GOLD_TELEGRAM_CHAT_ID", "")

UA = {"User-Agent": "gold-orb-monitor/1.0"}
RANGE_MIN, ENTRY_END, EXIT_MIN = 570, 599, 960  # 09:30 / 09:59 / 16:00 NY


# ---------------------------------------------------------------- time helpers
def _dst_offset(utc_dt):
    """US Eastern offset from UTC honoring DST rules (2nd Sun Mar -> 1st Sun Nov)."""
    year = utc_dt.year
    # DST start: second Sunday of March, 07:00 UTC (02:00 EST -> 03:00 EDT)
    mar1 = datetime(year, 3, 1, tzinfo=timezone.utc)
    dst_start = mar1 + timedelta(days=(6 - mar1.weekday()) % 7 + 7, hours=7)
    nov1 = datetime(year, 11, 1, tzinfo=timezone.utc)
    dst_end = nov1 + timedelta(days=(6 - nov1.weekday()) % 7, hours=6)  # 06:00 UTC
    return timedelta(hours=-4) if dst_start <= utc_dt < dst_end else timedelta(hours=-5)


def ny_dt(utc_dt):
    return utc_dt + _dst_offset(utc_dt)


def ny_now():
    return ny_dt(datetime.now(timezone.utc))


def ist_str_from_ny_minute(minute, ny_offset):
    """IST wall-clock string for a NY minute-of-day. IST = NY + (330 + |offset|) minutes."""
    ny_to_ist = 330 - int(ny_offset.total_seconds() // 60)   # EDT: 570, EST: 630
    ist = int((minute + ny_to_ist) % 1440)
    return f"{ist // 60:02d}:{ist % 60:02d}"


def ist_now():
    u = datetime.now(timezone.utc)
    m = u.hour * 60 + u.minute + 330
    return f"{(m // 60) % 24:02d}:{m % 60:02d}"


# ---------------------------------------------------------------- strategy engine
class StrategyConfig:
    def __init__(self, spread=0.45, commission_oz=0.06, min_range_spread_x=10.0,
                 target_rr=3.0, confirm_buffer=0.05, min_R_of_range=0.3,
                 order_lifetime_min=30, risk_pct=0.01, equity=5000.0,
                 min_oz=1.0, leverage=15, margin_cap_pct=0.9, price=4500.0):
        self.__dict__.update(locals())
        del self.__dict__["self"]


def position_size(R, cfg):
    oz = cfg.equity * cfg.risk_pct / max(R, 1e-9)
    oz = min(oz, cfg.leverage * cfg.equity * cfg.margin_cap_pct / cfg.price)
    if oz < cfg.min_oz:
        return cfg.min_oz
    return math.floor(oz * 10) / 10


def evaluate(candles, cfg):
    ev = []
    by_min = {c["minute"]: c for c in candles}
    rb = by_min.get(RANGE_MIN)
    if rb is None:
        return dict(state="PRE_OPEN", events=ev, position=None)
    rh, rl = float(rb["high"]), float(rb["low"])
    H = rh - rl
    if H <= 0:
        return dict(state="SKIPPED_BAD_CANDLE", events=ev, position=None)
    if H < cfg.min_range_spread_x * cfg.spread:
        ev.append((RANGE_MIN, "FILTER_FAIL", dict(range=round(H, 2),
                   need=round(cfg.min_range_spread_x * cfg.spread, 2))))
        return dict(state="SKIPPED_FILTER", events=ev, position=None,
                    range_high=rh, range_low=rl)
    ev.append((RANGE_MIN, "RANGE_SET", dict(range_high=round(rh, 2), range_low=round(rl, 2),
               height=round(H, 2))))
    direction = None
    confirm_min = None
    for m in range(RANGE_MIN + 1, ENTRY_END + 1):
        c = by_min.get(m)
        if c is None:
            continue
        up, dn = c["high"] >= rh, c["low"] <= rl
        if up and dn:
            ev.append((m, "DAY_SKIPPED_BOTH_BREAK", {}))
            return dict(state="SKIPPED_BOTH_BREAK", events=ev, position=None,
                        range_high=rh, range_low=rl)
        if up and direction is None:
            direction = 1
        elif dn and direction is None:
            direction = -1
        if direction is not None:
            if (direction == 1 and c["close"] >= rh) or (direction == -1 and c["close"] <= rl):
                confirm_min = m
                break
            if (direction == 1 and c["low"] <= rl) or (direction == -1 and c["high"] >= rh):
                ev.append((m, "DAY_DEAD_OPPOSITE_BREAK", {}))
                return dict(state="DAY_DEAD", events=ev, position=None,
                            range_high=rh, range_low=rl)
    if confirm_min is None:
        return dict(state="NO_CONFIRM", events=ev, position=None,
                    range_high=rh, range_low=rl)
    cb = by_min[confirm_min]
    if direction == 1:
        order_px = float(cb["high"]) + cfg.confirm_buffer
        stop_px = float(cb["low"]) - cfg.confirm_buffer
    else:
        order_px = float(cb["low"]) - cfg.confirm_buffer
        stop_px = float(cb["high"]) + cfg.confirm_buffer
    R = abs(order_px - stop_px)
    if R < cfg.min_R_of_range * H:
        ev.append((confirm_min, "ORDER_REJECTED_NOISE_R", dict(R=round(R, 2),
                   need=round(cfg.min_R_of_range * H, 2))))
        return dict(state="ORDER_REJECTED", events=ev, position=None,
                    range_high=rh, range_low=rl)
    tgt_px = order_px + direction * cfg.target_rr * R
    expires = min(confirm_min + cfg.order_lifetime_min, ENTRY_END)
    oz = position_size(R, cfg)
    order = dict(direction=direction, order=order_px, stop=stop_px, target=tgt_px, R=R,
                 expires_min=expires, oz=oz)
    ev.append((confirm_min, "SIGNAL_ORDER_PLACED", dict(
        side="BUY" if direction == 1 else "SELL", order=round(order_px, 2),
        stop=round(stop_px, 2), target=round(tgt_px, 2), R=round(R, 2), oz=oz,
        risk_usd=round(R * oz, 2), rr=f"1:{cfg.target_rr:g}", expires_min=expires)))
    fill_min = entry_px = None
    for m in range(confirm_min + 1, expires + 1):
        c = by_min.get(m)
        if c is None:
            continue
        if (direction == 1 and c["low"] <= rl) or (direction == -1 and c["high"] >= rh):
            ev.append((m, "ORDER_CANCELLED_OPPOSITE_BREAK", {}))
            return dict(state="ORDER_CANCELLED", events=ev, position=None,
                        range_high=rh, range_low=rl)
        if (direction == 1 and c["high"] >= order_px) or (direction == -1 and c["low"] <= order_px):
            fill_min = m
            gap_ok = ((direction == 1 and c["open"] <= order_px) or
                      (direction == -1 and c["open"] >= order_px))
            entry_px = order_px if gap_ok else float(c["open"])
            break
    if fill_min is None:
        ev.append((expires, "ORDER_EXPIRED_UNFILLED", {}))
        return dict(state="ORDER_EXPIRED", events=ev, position=None,
                    range_high=rh, range_low=rl)
    ev.append((fill_min, "ENTRY_FILLED", dict(side="BUY" if direction == 1 else "SELL",
               entry=round(entry_px, 2), stop=round(stop_px, 2), target=round(tgt_px, 2),
               R=round(R, 2), oz=oz)))
    pnl = None
    exit_min = exit_px = reason = None
    for m in range(fill_min + 1, EXIT_MIN + 1):
        c = by_min.get(m)
        if c is None:
            continue
        hit_stop = c["low"] <= stop_px if direction == 1 else c["high"] >= stop_px
        hit_tgt = c["high"] >= tgt_px if direction == 1 else c["low"] <= tgt_px
        if hit_stop:
            pnl, exit_min, exit_px, reason = -R, m, stop_px, "stop"
            break
        if hit_tgt:
            pnl, exit_min, exit_px, reason = cfg.target_rr * R, m, tgt_px, "target"
            break
    if pnl is None:
        last = candles[-1]
        exit_min = EXIT_MIN
        exit_px = float(last["close"])
        pnl = (exit_px - entry_px) * direction
        reason = "time"
    net_usd = pnl - cfg.spread - cfg.commission_oz
    ev.append((exit_min, "EXIT", dict(reason=reason, exit=round(exit_px, 2),
               pnl_R=round(pnl / R, 2), pnl_usd=round(net_usd * oz, 2))))
    position = dict(direction=direction, entry=entry_px, stop=stop_px, target=tgt_px,
                    R=R, oz=oz, fill_min=fill_min, exit_min=exit_min, exit_px=exit_px,
                    reason=reason, net_usd=net_usd * oz, pnlR=pnl / R)
    return dict(state="TRADED", events=ev, position=position,
                range_high=rh, range_low=rl)


# ---------------------------------------------------------------- data feeds
def fetch_candles_binance(limit=320):
    url = ("https://data-api.binance.vision/api/v3/klines?symbol=PAXGUSDT&interval=1m&limit="
           + str(limit))
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=12) as r:
        ks = json.loads(r.read())
    now_ms = datetime.now(timezone.utc).timestamp() * 1000
    out = []
    for k in ks:
        if k[6] > now_ms:        # skip the still-forming candle
            continue
        dt = ny_dt(datetime.fromtimestamp(k[0] / 1000, tz=timezone.utc))
        out.append(dict(day=dt.strftime("%Y-%m-%d"), minute=dt.hour * 60 + dt.minute,
                        open=float(k[1]), high=float(k[2]), low=float(k[3]), close=float(k[4])))
    return out


def fetch_candles_yahoo():
    url = "https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval=1m&range=1d"
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=12) as r:
        j = json.loads(r.read())
    res = j["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    out = []
    for i, t in enumerate(res["timestamp"]):
        if q["open"][i] is None:
            continue
        dt = ny_dt(datetime.fromtimestamp(t, tz=timezone.utc))
        out.append(dict(day=dt.strftime("%Y-%m-%d"), minute=dt.hour * 60 + dt.minute,
                        open=float(q["open"][i]), high=float(q["high"][i]),
                        low=float(q["low"][i]), close=float(q["close"][i])))
    return out


def fetch_candles():
    try:
        cs = fetch_candles_binance()
        if cs:
            return cs, "binance PAXG/USDT (tokenized spot gold)"
    except Exception:
        pass
    cs = fetch_candles_yahoo()
    return cs, "yahoo GC=F (COMEX futures)"


# ---------------------------------------------------------------- supabase REST
def supa(method, path, body=None, prefer=None):
    url = SUPA_URL + path
    data = json.dumps(body).encode() if body is not None else None
    headers = dict(UA)
    headers.update({"apikey": SUPA_KEY, "Authorization": "Bearer " + SUPA_KEY,
                    "Content-Type": "application/json"})
    if prefer:
        headers["Prefer"] = prefer
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=12) as r:
        txt = r.read().decode()
    return json.loads(txt) if txt else None


def get_config():
    try:
        rows = supa("GET", "/rest/v1/gt_config?select=*")
        if rows:
            r = rows[0]
            return dict(base_equity=float(r.get("base_equity") or 5000),
                        risk_pct=float(r.get("risk_pct") or 0.01),
                        spread=float(r.get("spread") or 0.45),
                        commission_oz=float(r.get("commission_oz") or 0.06),
                        leverage=int(r.get("leverage") or 15))
    except Exception:
        pass
    return dict(base_equity=5000.0, risk_pct=0.01, spread=0.45, commission_oz=0.06, leverage=15)


def get_equity(base):
    try:
        rows = supa("GET", "/rest/v1/gt_trades?select=pnl_usd")
        return base + sum(float(r["pnl_usd"]) for r in rows)
    except Exception:
        return base


def telegram(text):
    if not (TG_TOKEN and TG_CHAT):
        return False
    url = ("https://api.telegram.org/bot" + TG_TOKEN + "/sendMessage?"
           + urllib.parse.urlencode(dict(chat_id=TG_CHAT, text=text, parse_mode="HTML")))
    try:
        urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=8).read()
        return True
    except Exception:
        return False


# ---------------------------------------------------------------- endpoints
@app.get("/api/health")
def health():
    return dict(ok=True, supabase=bool(SUPA_URL and SUPA_KEY),
                telegram=bool(TG_TOKEN and TG_CHAT), ny_time=ny_now().strftime("%H:%M:%S"))


@app.get("/api/tick")
def tick(secret: str = ""):
    if CRON_SECRET and secret != CRON_SECRET:
        return JSONResponse(dict(ok=False, error="bad secret"), status_code=403)
    candles, feed = fetch_candles()
    if not candles:
        return dict(ok=True, note="no candles (market closed?)", feed=feed)
    day = candles[-1]["day"]
    now_min = ny_now().hour * 60 + ny_now().minute
    today = [c for c in candles if c["day"] == day and c["minute"] <= now_min]
    cfg_d = get_config()
    equity = get_equity(cfg_d["base_equity"])
    cfg = StrategyConfig(spread=cfg_d["spread"], commission_oz=cfg_d["commission_oz"],
                         risk_pct=cfg_d["risk_pct"], equity=equity,
                         leverage=cfg_d["leverage"], price=today[-1]["close"])
    res = evaluate(today, cfg)
    # dedupe against persisted events
    try:
        existing = supa("GET", f"/rest/v1/gt_events?select=minute,type&day=eq.{day}")
        have = {(r["minute"], r["type"]) for r in existing}
    except Exception:
        have = set()
    new_events = [(m, t, p) for (m, t, p) in res["events"] if m <= now_min and (m, t) not in have]
    if new_events:
        supa("POST", "/rest/v1/gt_events",
             [dict(day=day, minute=m, type=t, payload=p) for m, t, p in new_events],
             prefer="resolution=ignore-duplicates")
    # trade row on EXIT
    exit_ev = next((p for m, t, p in new_events if t == "EXIT"), None)
    if exit_ev and res.get("position"):
        pos = res["position"]
        supa("POST", "/rest/v1/gt_trades",
             dict(day=day, side="BUY" if pos["direction"] == 1 else "SELL",
                  entry=round(pos["entry"], 2), stop=round(pos["stop"], 2),
                  target=round(pos["target"], 2), exit_px=round(pos["exit_px"], 2),
                  reason=pos["reason"], r=round(pos["R"], 2),
                  pnl_usd=round(pos["net_usd"], 2), oz=pos["oz"],
                  equity_after=round(equity + pos["net_usd"], 2)),
             prefer="resolution=ignore-duplicates")
    # telegram for new signal/fill/exit events
    for m, t, p in new_events:
        ny_lbl = f"{m // 60:02d}:{m % 60:02d} NY / {ist_str_from_ny_minute(m, _dst_offset(datetime.now(timezone.utc)))} IST"
        if t == "SIGNAL_ORDER_PLACED":
            arrow = "🟢" if p["side"] == "BUY" else "🔴"
            telegram(f"{arrow} <b>GOLD {p['side']} SIGNAL</b> {day} ({ny_lbl})\n"
                     f"Entry stop-order: <b>{p['order']}</b>\nStop-loss: <b>{p['stop']}</b> (R={p['R']})\n"
                     f"Take-profit (1:3): <b>{p['target']}</b>\nSize: {p['oz']} oz | Risk ${p['risk_usd']:.0f}")
        elif t == "ENTRY_FILLED":
            telegram(f"⚡ <b>FILLED</b> {p['side']} @ {p['entry']} — SL {p['stop']} / TP {p['target']}")
        elif t == "EXIT":
            icon = "✅" if p["pnl_usd"] > 0 else "🛑"
            telegram(f"{icon} <b>EXIT — {p['reason'].upper()}</b> @ {p['exit']}\n"
                     f"P/L: {p['pnl_usd']:+.2f} USD ({p['pnl_R']:+.2f}R)")
    # display state from emitted events only
    all_day = supa("GET", f"/rest/v1/gt_events?select=minute,type,payload&day=eq.{day}") or []
    types = [t for _, t, _ in all_day]
    if now_min < RANGE_MIN:
        state = "PRE_OPEN"
    elif "EXIT" in types:
        state = "TRADED"
    elif "ENTRY_FILLED" in types:
        state = "IN_POSITION"
    elif "SIGNAL_ORDER_PLACED" in types:
        state = "ORDER_PENDING"
    elif "FILTER_FAIL" in types:
        state = "SKIPPED_FILTER"
    elif "DAY_SKIPPED_BOTH_BREAK" in types:
        state = "SKIPPED_BOTH_BREAK"
    elif "RANGE_SET" in types:
        state = "RANGE_SET"
    else:
        state = res["state"]
    snap = dict(state=state, feed=feed, equity=round(equity, 2),
                events=[dict(minute=m, type=t, payload=p) for m, t, p in all_day])
    supa("POST", "/rest/v1/gt_state",
         dict(day=day, ny_minute=now_min, spot=today[-1]["close"], state=state,
              range_high=res.get("range_high"), range_low=res.get("range_low"),
              snapshot=snap, updated_at=datetime.now(timezone.utc).isoformat()),
         prefer="resolution=merge-duplicates")
    return dict(ok=True, day=day, state=state, new_events=[t for _, t, _ in new_events],
                feed=feed, equity=round(equity, 2))


@app.get("/api/state")
def state():
    try:
        rows = supa("GET", "/rest/v1/gt_state?order=day.desc&limit=1")
        s = rows[0] if rows else None
    except Exception:
        s = None
    cfg = get_config()
    equity = get_equity(cfg["base_equity"])
    trades = supa("GET", "/rest/v1/gt_trades?select=*&order=day.desc&limit=200") or []
    wins = sum(1 for t in trades if float(t["pnl_usd"]) > 0)
    ny = ny_now()
    now_min = ny.hour * 60 + ny.minute
    snap = (s or {}).get("snapshot") or {}
    events = snap.get("events") or []
    sig = next((e["payload"] for e in reversed(events) if e["type"] == "SIGNAL_ORDER_PLACED"), None)
    filled = any(e["type"] == "ENTRY_FILLED" for e in events)
    exited = any(e["type"] == "EXIT" for e in events)
    order = pos = None
    if s and s.get("day") == ny.strftime("%Y-%m-%d"):
        if sig and not filled and not exited:
            order = dict(side=sig["side"], order=sig["order"], stop=sig["stop"],
                         target=sig["target"], R=sig["R"], oz=sig["oz"],
                         expires_min=sig.get("expires_min", ENTRY_END))
        elif filled and not exited:
            pos = dict(direction=1 if sig["side"] == "BUY" else -1, entry=sig["entry"],
                       stop=sig["stop"], target=sig["target"], R=sig["R"], oz=sig["oz"])
    ev_out = [dict(minute=e["minute"], type=e["type"], payload=e.get("payload") or {},
                   ist=ist_str_from_ny_minute(e["minute"], ny)) for e in events]
    return dict(
        mode="live · XAU/USD via " + (snap.get("feed") or "feed") if s else "waiting for first tick (Supabase cron)",
        feed_ok=True,
        feed_name=snap.get("feed", "cron pending"),
        telegram=bool(TG_TOKEN and TG_CHAT),
        virtual_day=(s or {}).get("day"),
        ny_time=ny.strftime("%H:%M:%S"), ist_time=ist_now(), ny_minute=now_min,
        spot=float(s["spot"]) if s else None,
        state=(s or {}).get("state", "BOOTING"),
        range_high=s.get("range_high") if s else None,
        range_low=s.get("range_low") if s else None,
        order=order, position=pos,
        equity=round(equity, 2),
        stats=dict(trades=len(trades), wins=wins,
                   pnl_usd=round(sum(float(t["pnl_usd"]) for t in trades), 2)),
        events=ev_out,
        config=dict(spread=cfg["spread"], risk_pct=cfg["risk_pct"], equity=round(equity, 2),
                    commission_oz=cfg["commission_oz"], leverage=cfg["leverage"]),
    )


@app.get("/api/trades")
def trades():
    t = supa("GET", "/rest/v1/gt_trades?select=*&order=day.desc&limit=200") or []
    equity = get_equity(get_config()["base_equity"])
    return dict(trades=t, stats=dict(trades=len(t),
                wins=sum(1 for x in t if float(x["pnl_usd"]) > 0),
                pnl_usd=round(sum(float(x["pnl_usd"]) for x in t), 2)), equity=round(equity, 2))


@app.get("/api/candles")
def candles(n: int = 90):
    cs, feed = fetch_candles()
    return JSONResponse(cs[-n:])


@app.post("/api/config")
def update_config(spread: float = None, risk_pct: float = None, base_equity: float = None):
    body = {}
    if spread is not None:
        body["spread"] = spread
    if risk_pct is not None:
        body["risk_pct"] = risk_pct
    if base_equity is not None:
        body["base_equity"] = base_equity
    if body:
        supa("PATCH", "/rest/v1/gt_config?id=eq.1", body)
    return get_config()
