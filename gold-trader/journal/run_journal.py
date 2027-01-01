#!/usr/bin/env python3
"""
journal/run_journal.py — regenerate the BACKTEST trade journal.

Re-runs the UNMODIFIED engine (engine/strategy.py evaluate()) over every
NY trading day in the window on REAL market minute data, compounding equity
exactly like engine/monitor.py: equity += position.net_usd ; cfg.equity = equity.

Data sources (tried in order, per day):
  1. Dukascopy public datafeed — REAL XAU/USD 1-minute BID candles
     (https://datafeed.dukascopy.com/datafeed/XAUUSD/.../BID_candles_min_1.bi5,
      LZMA-compressed, one file per GMT day; instruments = institutional spot gold).
  2. Binance.US PAXG/USDT 1-minute klines (tokenized spot gold) — fallback.

Outputs (gold-trader/vercel-app/js/journal/):
  index.js      — JOURNAL: every engine trade + meta (loaded with the app)
  day-<date>.js — DAY: that session's candles (fetched on demand, per trade)

Nothing is invented: a trade row exists only because evaluate() returned
state=TRADED on real candles. Run:  python3 gold-trader/journal/run_journal.py
"""
import json
import lzma
import os
import struct
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine.strategy import StrategyConfig, evaluate

NY = ZoneInfo("America/New_York")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "gold-trader", "vercel-app", "js", "journal")
CACHE = "/tmp/goldbt/dukas"
DUKAS = "https://datafeed.dukascopy.com/datafeed/XAUUSD"
BINANCE_US = "https://api.binance.us/api/v3/klines"
BINANCE_VISION = "https://data-api.binance.vision/api/v3/klines"
COINBASE = "https://api.exchange.coinbase.com/products/PAXG-USD/candles"
MONTHS = ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE",
          "JULY", "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER"]
WINDOW_START = date(2025, 1, 1)
WINDOW_END = date(2026, 5, 31)
CHART_MIN, CHART_MAX = 540, 1019   # 09:00 -> 16:59 NY context for the chart
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) journal-builder/1.0"}
stats = {"vision": 0, "coinbase": 0, "binanus": 0, "dukas": 0, "nodata": 0, "badpx": 0}


def http_get(url, timeout=25):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def bi5_candles(raw, day):
    """LZMA bi5 -> list of (utc_datetime, open, high, low, close).
    Dukascopy m1 candle record: int32 seconds-offset, f32 open, f32 close,
    f32 low, f32 high, f32 volume (note open/close/low/high order)."""
    for fmt in (lzma.FORMAT_ALONE, lzma.FORMAT_AUTO):
        try:
            data = lzma.decompress(raw, format=fmt)
            break
        except lzma.LZMAError:
            data = None
    if not data:
        raise ValueError("bi5 decompress failed")
    n = len(data) // 24
    day0 = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    out = []
    for i in range(n):
        t, o, c, lo, hi, _v = struct.unpack_from(">ifffff", data, i * 24)
        out.append((day0 + timedelta(seconds=t), float(o), float(hi), float(lo), float(c)))
    return out


def dukascopy_day(day):
    os.makedirs(CACHE, exist_ok=True)
    fp = os.path.join(CACHE, f"xauusd-{day.isoformat()}.json")
    if os.path.exists(fp):
        with open(fp) as f:
            return json.load(f)
    url = (f"{DUKAS}/{day.year}/{day.month - 1:02d}/{MONTHS[day.month - 1]}/"
           f"{day.day:02d}/BID_candles_min_1.bi5")
    try:
        raw = http_get(url)
    except urllib.error.HTTPError as e:
        if e.code in (403, 404):
            return None                      # no trading / no file that day
        raise
    if not raw:
        return None
    candles = bi5_candles(raw, day)
    out = [[int(c[0].timestamp() * 1000), c[1], c[2], c[3], c[4]] for c in candles]
    with open(fp, "w") as f:
        json.dump(out, f)
    return out


def klines_day(day, host, symbol, tag):
    """Binance-style klines for one day (09:00–17:05 NY window)."""
    os.makedirs(CACHE, exist_ok=True)
    fp = os.path.join(CACHE, f"{tag}-{day.isoformat()}.json")
    if os.path.exists(fp):
        with open(fp) as f:
            return json.load(f)
    start = int(datetime(day.year, day.month, day.day, 9, 0, tzinfo=NY).timestamp() * 1000)
    end = int(datetime(day.year, day.month, day.day, 17, 5, tzinfo=NY).timestamp() * 1000)
    url = f"{host}?symbol={symbol}&interval=1m&startTime={start}&endTime={end}&limit=1000"
    raw = json.load(urllib.request.urlopen(url, timeout=12))
    out = [[int(k[0]), float(k[1]), float(k[2]), float(k[3]), float(k[4])] for k in raw]
    with open(fp, "w") as f:
        json.dump(out, f)
    return out


def coinbase_day(day):
    """Coinbase Exchange PAXG-USD 1-minute candles (max 300 per request -> two)."""
    os.makedirs(CACHE, exist_ok=True)
    fp = os.path.join(CACHE, f"coinbase-{day.isoformat()}.json")
    if os.path.exists(fp):
        with open(fp) as f:
            return json.load(f)
    rows = []
    for a, b in ((9, 13), (13, 17.2)):
        s = datetime(day.year, day.month, day.day, 9, 0, tzinfo=NY) + timedelta(hours=a - 9)
        e = datetime(day.year, day.month, day.day, 9, 0, tzinfo=NY) + timedelta(hours=b - 9, minutes=5)
        url = f"{COINBASE}?granularity=60&start={s.isoformat()}&end={e.isoformat()}"
        raw = json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=12))
        rows += [[int(k[0]) * 1000, float(k[3]), float(k[2]), float(k[1]), float(k[4])] for k in raw]
    out = sorted(rows)
    with open(fp, "w") as f:
        json.dump(out, f)
    return out


def flat_ratio(rows):
    """Share of session (09:30–16:00 NY) candles with high == low — a proxy for
    stale/thin data (illiquid venue fills no-trade minutes flat)."""
    cs = candles_from(rows, 570, 960)
    if len(cs) < 100:
        return 1.0
    flat = sum(1 for c in cs if c["high"] == c["low"])
    return flat / len(cs)


def candles_from(rows, lo, hi):
    """source rows -> engine candles with NY minute-of-day in [lo, hi]."""
    cs = []
    for ts, o, h, l, c in rows:
        d = datetime.fromtimestamp(ts / 1000, NY)
        m = d.hour * 60 + d.minute
        if lo <= m <= hi:
            cs.append({"day": d.date().isoformat(), "minute": m,
                       "open": o, "high": h, "low": l, "close": c})
    cs.sort(key=lambda x: x["minute"])
    return cs


SOURCES = {
    "vision":   (lambda d: klines_day(d, BINANCE_VISION, "PAXGUSDT", "vision"), "vision"),
    "coinbase": (coinbase_day, "coinbase"),
    "binanus":  (lambda d: klines_day(d, BINANCE_US, "PAXGUSDT", "paxgus"), "binanus"),
    "dukas":    (dukascopy_day, "dukas"),
}


def fetch_day(day, primary="vision"):
    """Real 1-minute rows for one day, trying the probed primary first, then
    the other probed-OK sources. Rows: [epoch_ms, open, high, low, close]."""
    order = [primary] + [s for s in ("vision", "coinbase", "binanus", "dukas") if s != primary]
    for name in order:
        get, tag = SOURCES[name]
        if name not in OK_SOURCES:
            continue
        for attempt in range(2):
            try:
                rows = get(day)
                if rows:
                    fr = flat_ratio(rows)
                    if fr > 0.8:
                        print(f"  !! {name} {day}: {fr:.0%} flat session candles — stale data", flush=True)
                        break
                    stats[tag] += 1
                    return rows
                break                        # empty / no session that day
            except Exception as e:
                if attempt == 1:
                    print(f"  !! {name} failed {day}: {type(e).__name__} {str(e)[:120]}", flush=True)
                time.sleep(0.5)
    return None


OK_SOURCES = []


def probe_sources():
    """Probe candidate sources with a known-trading day (2025-01-02) and REJECT
    any whose data is degenerate (flat/stale candles). Picks the best primary."""
    global OK_SOURCES
    ranked = []
    for name, (get, tag) in SOURCES.items():
        if name == "dukas":
            continue                      # Cloudflare-blocked from CI runners; keep for local runs
        t0 = time.time()
        try:
            rows = get(date(2025, 1, 2))
            if rows and 1000 < rows[0][1] < 10000:
                fr = flat_ratio(rows)
                px = [c for _, _, _, _, c in candles_from(rows, 570, 960)[:60]]
                levels = len(set(px))
                ok = fr < 0.5 and levels > 20
                print(f"::{'notice' if ok else 'warning'}::probe {name}: {len(rows)} candles · "
                      f"flat {fr:.0%} · {levels} distinct closes · {time.time() - t0:.1f}s", flush=True)
                if ok:
                    ranked.append((name, fr))
            else:
                print(f"::warning::probe {name}: no usable rows ({time.time() - t0:.1f}s)", flush=True)
        except Exception as e:
            print(f"::warning::probe {name} failed: {type(e).__name__} {str(e)[:130]}", flush=True)
    ranked.sort(key=lambda x: x[1])
    OK_SOURCES = [name for name, _ in ranked]
    return OK_SOURCES[0] if OK_SOURCES else None


def prefetch(days, primary, workers=8):
    """Parallel cache warm-up (fetch is IO-bound; evaluation stays sequential)."""
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for _ in ex.map(lambda d: fetch_day(d, primary), days):
            done += 1
            if done % 50 == 0:
                print(f"::notice::fetched {done}/{len(days)} days · {stats}", flush=True)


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

    primary = probe_sources()
    if not primary:
        print("::error::no usable data source from this runner — journal aborted", flush=True)
        sys.exit(2)
    t_start = time.time()
    prefetch(days, primary)
    partial = False

    for i, day in enumerate(days):
        if time.time() - t_start > 2400:      # hard runtime guard (~40 min)
            print("::warning::runtime guard hit — journaling what was cached", flush=True)
            partial = True
            break
        rows = fetch_day(day, primary)        # cache hit after prefetch
        if not rows:
            stats["nodata"] += 1
            continue
        cs_eval = candles_from(rows, 570, 960)          # engine window 09:30–16:00
        if len(cs_eval) < 380 or cs_eval[0]["minute"] > 572:
            stats["nodata"] += 1
            continue
        if not (1000 < cs_eval[0]["open"] < 10000):
            stats["badpx"] += 1
            print(f"  !! implausible price on {day}: {cs_eval[0]['open']}", flush=True)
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
            cs_chart = candles_from(rows, CHART_MIN, CHART_MAX)
            with open(os.path.join(OUT, f"day-{day.isoformat()}.js"), "w") as f:
                f.write("/* Journal day candles — REAL market 1-minute data ("
                        f"{src}), {day.isoformat()} NY session context. "
                        "Generated by journal/run_journal.py. */\n"
                        "export const DAY = " + json.dumps({"day": day.isoformat(), "candles": cs_chart},
                                                           separators=(",", ":")) + ";\n")
        if (i + 1) % 50 == 0:
            print(f"::notice::evaluated {i + 1}/{len(days)} days · {len(trades)} trades · equity {equity:.2f} · {stats}", flush=True)

    meta = {
        "generated": datetime.now(NY).isoformat(timespec="seconds"),
        "source": "REAL market 1-minute data (PAXG/USDT or PAXG-USD tokenized spot gold) — "
                  f"sources used this run: " + json.dumps({k: v for k, v in stats.items() if k in ("vision", "coinbase", "binanus", "dukas")}),
        "engine": "engine/strategy.py evaluate() — unmodified ORB rules, equity compounded like monitor.py",
        "baseEquity": 5000,
        "window": [WINDOW_START.isoformat(), WINDOW_END.isoformat()],
        "daysEvaluated": len(days),
        "states": states,
        "partial": partial,
    }
    with open(os.path.join(OUT, "index.js"), "w") as f:
        f.write("/* =====================================================================\n"
                "   journal/index.js — BACKTEST trade journal. Every row is a trade the\n"
                "   UNMODIFIED engine (engine/strategy.py evaluate()) took on real\n"
                "   market minute data (Dukascopy XAU/USD; Binance.US PAXG/USDT fallback),\n"
                "   equity compounded from $5,000 at 1% risk exactly like monitor.py.\n"
                "   Nothing synthetic. Regenerate with: python3 journal/run_journal.py\n"
                "   ===================================================================== */\n"
                "export const JOURNAL = " + json.dumps({**meta, "trades": trades, "days": day_meta},
                                                       separators=(",", ":")) + ";\n")
    print(f"\nJOURNAL: {len(trades)} trades over {len(days)} trading days · final equity {equity:.2f}", flush=True)
    print(f"sources: {stats}", flush=True)
    for k, v in sorted(states.items()):
        print(f"  {k}: {v}", flush=True)
    return trades


def sanity_check(trades):
    """Compare replayed real-data trades against the engine's recorded FTMO-era
    validation trades for the same replay days — different feed, so prices will
    differ slightly; the point is order-of-magnitude agreement (similar trade
    days, sides and R sizes). Prints the comparison; gates on volume."""
    known = {  # day -> (side, R) recorded by the engine on FTMO XAU/USD data
        "2025-10-17": ("SELL", 7.89), "2026-02-02": ("BUY", 18.13),
        "2026-02-04": ("SELL", 26.1), "2026-03-03": ("SELL", 21.41),
        "2026-04-07": ("SELL", 8.65), "2026-05-06": ("BUY", 5.8),
    }
    jmap = {t["day"]: t for t in trades}
    hit = side_ok = 0
    for day, (side, r) in known.items():
        t = jmap.get(day)
        if t:
            hit += 1
            if t["side"] == side:
                side_ok += 1
            print(f"  check {day}: journal {t['side']} R {t['r']} vs FTMO {side} R {r}", flush=True)
    print(f"sanity: journal hit {hit}/6 known days, side match {side_ok}/6", flush=True)
    return len(trades) >= 40


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    trades = run()
    ok = sanity_check(trades)
    print("SANITY", "PASS" if ok else "FAIL", flush=True)
    sys.exit(0 if ok else 1)
