#!/usr/bin/env python3
"""
journal/run_journal.py — regenerate the BACKTEST trade journal.

Re-runs the UNMODIFIED engine (engine/strategy.py evaluate()) over every
NY trading day in the window on REAL market minute data (Binance PAXG/USDT
1-minute klines, data-api.binance.vision — the same real-data source the
site's replay uses), compounding equity exactly like engine/monitor.py:
    equity += position.net_usd ; cfg.equity = equity

Outputs (gold-trader/vercel-app/js/journal/):
  index.js      — JOURNAL: every engine trade + meta (loaded with the app)
  day-<date>.js — DAY: that session's candles (fetched on demand, per trade)

Nothing is invented: a trade row exists only because evaluate() returned
state=TRADED on real candles. Run:  python3 journal/run_journal.py
"""
import json
import os
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine.strategy import StrategyConfig, evaluate

NY = ZoneInfo("America/New_York")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "gold-trader", "vercel-app", "js", "journal")
CACHE = "/tmp/goldbt/paxg"
API = "https://data-api.binance.vision/api/v3/klines"
WINDOW_START = date(2025, 1, 1)
WINDOW_END = date(2026, 5, 31)
CHART_MIN, CHART_MAX = 540, 1019   # 09:00 -> 16:59 NY context for the chart


def fetch_day(day: date):
    """Real 1-minute klines for one NY day, 09:00–17:05 window. Cached."""
    os.makedirs(CACHE, exist_ok=True)
    fp = os.path.join(CACHE, f"{day.isoformat()}.json")
    if os.path.exists(fp):
        with open(fp) as f:
            return json.load(f)
    start = int(datetime(day.year, day.month, day.day, 9, 0, tzinfo=NY).timestamp() * 1000)
    end = int(datetime(day.year, day.month, day.day, 17, 5, tzinfo=NY).timestamp() * 1000)
    url = f"{API}?symbol=PAXGUSDT&interval=1m&startTime={start}&endTime={end}&limit=1000"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=20) as r:
                raw = json.load(r)
            time.sleep(0.12)
            out = [[int(k[0]), k[1], k[2], k[3], k[4]] for k in raw]
            with open(fp, "w") as f:
                json.dump(out, f)
            return out
        except Exception as e:
            if attempt == 3:
                print(f"  !! fetch failed {day}: {e}", flush=True)
                return None
            time.sleep(1.5 * (attempt + 1))
    return None


def candles_from(raw, lo, hi):
    """klines -> engine candles with NY minute-of-day, minutes in [lo, hi]."""
    cs = []
    for ts, o, h, l, c in raw:
        d = datetime.fromtimestamp(ts / 1000, NY)
        m = d.hour * 60 + d.minute
        if lo <= m <= hi:
            cs.append({"day": d.date().isoformat(), "minute": m,
                       "open": float(o), "high": float(h), "low": float(l), "close": float(c)})
    cs.sort(key=lambda x: x["minute"])
    return cs


def run():
    equity = 5000.0
    trades, day_meta = [], {}
    states = {}
    days = []
    d = WINDOW_START
    while d <= WINDOW_END:
        if d.weekday() < 5:            # XAU trades Mon–Fri NY
            days.append(d)
        d += timedelta(days=1)

    for i, day in enumerate(days):
        raw = fetch_day(day)
        if not raw:
            continue
        cs_eval = candles_from(raw, 570, 960)          # engine window 09:30–16:00
        if len(cs_eval) < 380 or cs_eval[0]["minute"] > 572:
            states["NO_DATA"] = states.get("NO_DATA", 0) + 1
            continue
        cfg = StrategyConfig()
        cfg.equity = equity
        cfg.price = cs_eval[0]["open"]                 # real price for the margin cap
        res = evaluate(cs_eval, cfg)
        st = res["state"]
        states[st] = states.get(st, 0) + 1
        if st == "TRADED" and res.get("position"):
            p = res["position"]
            equity += p["net_usd"]
            trades.append({
                "day": day.isoformat(), "side": "BUY" if p["direction"] == 1 else "SELL",
                "entry": round(p["entry"], 2), "stop": round(p["stop"], 2),
                "target": round(p["target"], 2), "exit_px": round(p["exit_px"], 2),
                "reason": p["reason"], "r": round(p["R"], 2),
                "pnl_usd": round(p["net_usd"], 2), "oz": p["oz"],
                "equity_after": round(equity, 2),
                "range_high": res.get("range_high"), "range_low": res.get("range_low"),
                "confirm_min": res.get("confirm_min"), "fill_min": res.get("fill_min"),
                "exit_min": p["exit_min"], "state": st,
            })
            day_meta[day.isoformat()] = {"range_high": res.get("range_high"),
                                         "range_low": res.get("range_low")}
            cs_chart = candles_from(raw, CHART_MIN, CHART_MAX)
            with open(os.path.join(OUT, f"day-{day.isoformat()}.js"), "w") as f:
                f.write("/* Journal day candles — REAL Binance PAXG/USDT 1-minute data, "
                        f"{day.isoformat()} 09:00–17:00 ET. Generated by journal/run_journal.py. */\n"
                        "export const DAY = " + json.dumps({"day": day.isoformat(), "candles": cs_chart},
                                                           separators=(",", ":")) + ";\n")
        if (i + 1) % 50 == 0:
            print(f"  … {i + 1}/{len(days)} days · {len(trades)} trades · equity {equity:.2f}")

    meta = {
        "generated": datetime.now(NY).isoformat(timespec="seconds"),
        "source": "Binance PAXG/USDT 1-minute klines (real market data, data-api.binance.vision)",
        "engine": "engine/strategy.py evaluate() — unmodified ORB rules, equity compounded like monitor.py",
        "baseEquity": 5000,
        "window": [WINDOW_START.isoformat(), WINDOW_END.isoformat()],
        "daysEvaluated": len(days),
        "states": states,
    }
    with open(os.path.join(OUT, "index.js"), "w") as f:
        f.write("/* =====================================================================\n"
                "   journal/index.js — BACKTEST trade journal. Every row is a trade the\n"
                "   UNMODIFIED engine (engine/strategy.py evaluate()) took on real\n"
                "   market minute data (Binance PAXG/USDT 1m), equity compounded from\n"
                "   $5,000 at 1% risk exactly like engine/monitor.py. Nothing synthetic.\n"
                "   Regenerate with: python3 journal/run_journal.py\n"
                "   ===================================================================== */\n"
                "export const JOURNAL = " + json.dumps({**meta, "trades": trades, "days": day_meta},
                                                       separators=(",", ":")) + ";\n")
    print(f"\nJOURNAL: {len(trades)} trades over {len(days)} trading days · final equity {equity:.2f}", flush=True)
    for k, v in sorted(states.items()):
        print(f"  {k}: {v}")
    return trades


def sanity_dec23():
    """Cross-check: the runner's pipeline must reproduce the known Dec-23 engine verdict."""
    raw = fetch_day(date(2026, 12, 23))
    cs = candles_from(raw, 570, 960)
    cfg = StrategyConfig()
    cfg.price = cs[0]["open"]
    res = evaluate(cs, cfg)
    sig = next((p for m, t, p in res["events"] if t == "SIGNAL_ORDER_PLACED"), None)
    ext = next((p for m, t, p in res["events"] if t == "EXIT"), None)
    fill = next((m for m, t, p in res["events"] if t == "ENTRY_FILLED"), None)
    ok = (sig and ext and fill == 572
          and abs(sig["order"] - 3571.07) < 0.01 and abs(sig["stop"] - 3569.29) < 0.01
          and abs(sig["R"] - 1.78) < 0.01 and ext["reason"] == "stop"
          and abs(ext["exit"] - 3569.29) < 0.01 and res["range_high"] == 3568.99
          and res["range_low"] == 3564.31)
    print(f"DEC-23 sanity: {'PASS' if ok else 'FAIL'} "
          f"(sig {sig['order'] if sig else None}/{sig['stop'] if sig else None}, fill {fill}, "
          f"exit {ext['exit'] if ext else None} {ext['reason'] if ext else None}, "
          f"rh {res['range_high']} rl {res['range_low']})", flush=True)
    return ok


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    trades = run()
    ok = sanity_dec23()
    print("SANITY", "PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)
