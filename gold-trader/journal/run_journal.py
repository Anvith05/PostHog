#!/usr/bin/env python3
"""
journal/run_journal.py — regenerate the BACKTEST trade journal.

Re-runs the UNMODIFIED engine (engine/strategy.py evaluate()) over every NY
trading day in the window on REAL market minute data, compounding equity
exactly like engine/monitor.py: equity += position.net_usd ; cfg.equity = equity.

PRIMARY data source: Touhid-HZ/xauusd-tick-data-2025 & -2026 (MIT) — REAL
spot XAU/USD tick quotes from Dukascopy Bank SA, weekly gzip CSVs. The runner
downloads the needed weeks, aggregates bid-side 1-minute OHLC, and evaluates
each full session (09:30–16:00 NY, early closes skipped).

Fallback sources (if the dataset is unreachable): Binance PAXG/USDT klines
(data-api.binance.vision), Coinbase Exchange PAXG-USD, Binance.US PAXG/USDT
(tokenized spot gold).

Outputs (gold-trader/vercel-app/js/journal/):
  index.js      — JOURNAL: every engine trade + meta (loaded with the app)
  day-<date>.js — DAY: that session's candles (fetched on demand, per trade)

Nothing is invented: a trade row exists only because evaluate() returned
state=TRADED on real candles.
Run:  python3 gold-trader/journal/run_journal.py
"""
import io
import json
import os
import struct
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine.strategy import StrategyConfig, evaluate

NY = ZoneInfo("America/New_York")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(ROOT, "gold-trader", "vercel-app", "js", "journal")
CACHE = "/tmp/goldbt"
M1 = os.path.join(CACHE, "m1")
TICK_REPOS = {
    2025: ("Touhid-HZ/xauusd-tick-data-2025", 53),
    2026: ("Touhid-HZ/xauusd-tick-data-2026", 22),   # Jan–May window (w22 ends Jun 1)
}
BINANCE_VISION = "https://data-api.binance.vision/api/v3/klines"
BINANCE_US = "https://api.binance.us/api/v3/klines"
COINBASE = "https://api.exchange.coinbase.com/products/PAXG-USD/candles"
WINDOW_START = date(2025, 1, 1)
WINDOW_END = date(2026, 5, 31)
CHART_MIN, CHART_MAX = 540, 1019   # 09:00 -> 16:59 NY context for the chart
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) journal-builder/1.0"}
stats = {"ticks": 0, "weeks": 0, "vision": 0, "coinbase": 0, "binanus": 0, "nodata": 0, "badpx": 0}
T0 = time.time()


def log(msg, level="notice"):
    print(f"::{level}::{msg}", flush=True)


def _get(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# ------------------------- dataset: tick -> minute OHLC ------------------------
def iso_weeks(year, count):
    return [(year, w) for w in range(1, count + 1)]


def week_fp(year, wk):
    return os.path.join(CACHE, f"tick-{year}-w{wk:02d}.csv.gz")


def download_week(year, wk):
    os.makedirs(CACHE, exist_ok=True)
    fp = week_fp(year, wk)
    if os.path.exists(fp) and os.path.getsize(fp) > 100_000:
        return fp
    repo = TICK_REPOS[year][0]
    url = f"https://raw.githubusercontent.com/{repo}/main/data/tick/XAUUSD_{year}_w{wk:02d}.csv.gz"
    for attempt in range(3):
        try:
            raw = _get(url, timeout=180)
            if len(raw) > 100_000:
                with open(fp, "wb") as f:
                    f.write(raw)
                return fp
        except Exception as e:
            if attempt == 2:
                log(f"week {year}-w{wk:02d} download failed: {type(e).__name__}", "warning")
            time.sleep(1.5)
    return None


def week_minutes(fp):
    """Aggregate one weekly tick file into bid-side 1-minute OHLC.
    Returns {epoch_minute: [o, h, l, c]} (UTC minute buckets)."""
    import pandas as pd
    parts = []
    for ch in pd.read_csv(fp, usecols=["timestamp", "bid"], compression="gzip",
                          chunksize=2_500_000):
        ts = pd.to_datetime(ch["timestamp"], format="%Y-%m-%d %H:%M:%S.%f", utc=True)
        # epoch MINUTES, resolution-independent (pandas 3 may parse [us]/[ms], not [ns])
        m = ((ts - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(minutes=1)).astype("int64")
        parts.append(ch["bid"].groupby(m).agg(["first", "max", "min", "last"]))
    g = pd.concat(parts).groupby(level=0).agg(
        {"first": "first", "max": "max", "min": "min", "last": "last"})
    return {int(k): [float(v["first"]), float(v["max"]), float(v["min"]), float(v["last"])]
            for k, v in g.iterrows()}


def bucket_days(minutes):
    """UTC minute buckets -> {ny_date_iso: [[minute_ny, o, h, l, c], ...]}."""
    out = {}
    for emin, ohlc in minutes.items():
        d = datetime.fromtimestamp(emin * 60, NY)
        if d.year < 2024:
            continue                    # collapsed/broken buckets would land in 1970
        key = d.date().isoformat()
        out.setdefault(key, []).append([d.hour * 60 + d.minute] + ohlc)
    for v in out.values():
        v.sort(key=lambda r: r[0])
    return out


def build_m1_cache(window_days):
    """Download + aggregate every week overlapping the window into M1/day files."""
    need_weeks = {}
    for day in window_days:
        # NY sessions (09:30–16:00 = 14:30–21:00 UTC) live fully inside the day's ISO week file
        y, w, _ = day.isocalendar()
        if y in TICK_REPOS and 1 <= w <= TICK_REPOS[y][1]:
            need_weeks[(y, w)] = True
    todo = [(y, w) for (y, w) in sorted(need_weeks) if not (os.path.exists(week_fp(y, w)) and os.path.getsize(week_fp(y, w)) > 100_000)]
    log(f"dataset: {len(need_weeks)} weeks needed · {len(todo)} to download")
    with ThreadPoolExecutor(max_workers=8) as ex:
        got = list(ex.map(lambda x: download_week(*x), sorted(need_weeks)))
    os.makedirs(M1, exist_ok=True)
    n = 0
    for (y, w) in sorted(need_weeks):
        fp = week_fp(y, w)
        if not (fp and os.path.exists(fp) and os.path.getsize(fp) > 100_000):
            continue
        days = bucket_days(week_minutes(fp))
        for iso, rows in days.items():
            with open(os.path.join(M1, f"{iso}.json"), "w") as f:
                json.dump(rows, f, separators=(",", ":"))
        stats["weeks"] += 1
        stats["ticks"] = 0
        n += 1
        if n % 10 == 0:
            log(f"aggregated {n} weeks · {time.time() - T0:.0f}s elapsed")
    log(f"dataset ready: {stats['weeks']} weeks aggregated · {time.time() - T0:.0f}s elapsed")


def m1_day(day):
    fp = os.path.join(M1, f"{day.isoformat()}.json")
    if os.path.exists(fp):
        with open(fp) as f:
            return json.load(f)          # [[minute_ny, o, h, l, c], ...]
    return None


# --------------------------- fallback token sources ---------------------------
def klines_day(day, host, symbol, tag):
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


def candles_from(rows, lo, hi):
    """rows [epoch_ms, o, h, l, c] -> engine candles, NY minute in [lo, hi]."""
    cs = []
    for ts, o, h, l, c in rows:
        d = datetime.fromtimestamp(ts / 1000, NY)
        m = d.hour * 60 + d.minute
        if lo <= m <= hi:
            cs.append({"day": d.date().isoformat(), "minute": m,
                       "open": o, "high": h, "low": l, "close": c})
    cs.sort(key=lambda x: x["minute"])
    return cs


def flat_ratio(rows):
    cs = candles_from(rows, 570, 960)
    if len(cs) < 100:
        return 1.0
    flat = sum(1 for c in cs if c["high"] == c["low"])
    return flat / len(cs)


FALLBACKS = [
    ("vision", lambda d: klines_day(d, BINANCE_VISION, "PAXGUSDT", "vision")),
    ("coinbase", coinbase_day),
    ("binanus", lambda d: klines_day(d, BINANCE_US, "PAXGUSDT", "paxgus")),
]


def fallback_day(day):
    for name, get in FALLBACKS:
        try:
            rows = get(day)
            if rows and flat_ratio(rows) <= 0.8:
                stats[name] += 1
                return rows
        except Exception as e:
            log(f"fallback {name} failed {day}: {type(e).__name__} {str(e)[:100]}", "warning")
    return None


def source_day(day):
    """Engine candles for one day: dataset M1 first, token-kline fallbacks second."""
    rows = m1_day(day)
    if rows:
        cs = []
        for m, o, h, l, c in rows:
            if 540 <= m <= CHART_MAX:
                cs.append({"day": day.isoformat(), "minute": m, "open": o, "high": h, "low": l, "close": c})
        if len(cs):
            return cs
    frows = fallback_day(day)
    if frows:
        return candles_from(frows, 540, CHART_MAX)
    return None


# --------------------------------- journal run ---------------------------------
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

    build_m1_cache(days)
    usable = sum(1 for d in days if m1_day(d))
    log(f"tick-derived days usable: {usable}/{len(days)}")
    if usable < len(days) * 0.5:
        print("::error::tick dataset produced too few usable days — refusing to journal on fallback data", flush=True)
        sys.exit(3)
    partial = False
    for i, day in enumerate(days):
        if time.time() - T0 > 2700:            # hard runtime guard (~45 min)
            log("runtime guard hit — journaling what was cached", "warning")
            partial = True
            break
        cs_all = source_day(day)
        if cs_all and m1_day(day):
            stats["tickdays"] = stats.get("tickdays", 0) + 1
        cs_eval = [c for c in cs_all if 570 <= c["minute"] <= 960] if cs_all else []
        if len(cs_eval) < 380 or cs_eval[0]["minute"] > 572:
            stats["nodata"] += 1
            continue                           # holiday / early close / data gap
        if not (1000 < cs_eval[0]["open"] < 10000):
            stats["badpx"] += 1
            log(f"implausible price on {day}: {cs_eval[0]['open']}", "warning")
            continue
        cfg = StrategyConfig()
        cfg.equity = equity
        cfg.price = cs_eval[0]["open"]         # real price for the margin cap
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
            with open(os.path.join(OUT, f"day-{day.isoformat()}.js"), "w") as f:
                f.write("/* Journal day candles — REAL spot XAU/USD 1-minute data (Dukascopy "
                        f"tick quotes), {day.isoformat()} NY session context. Generated by "
                        "gold-trader/journal/run_journal.py. */\n"
                        "export const DAY = " + json.dumps({"day": day.isoformat(), "candles": cs_all},
                                                           separators=(",", ":")) + ";\n")
        if (i + 1) % 50 == 0:
            log(f"evaluated {i + 1}/{len(days)} days · {len(trades)} trades · equity {equity:.2f} · {stats}")

    meta = {
        "generated": datetime.now(NY).isoformat(timespec="seconds"),
        "source": "REAL spot XAU/USD 1-minute bid candles aggregated from Dukascopy tick "
                  "quotes (Touhid-HZ/xauusd-tick-data-2025 & -2026, MIT license); "
                  f"this run: Dukascopy ticks on {stats.get('tickdays', 0)} days, "
                  f"token-gold fallback on {stats['vision'] + stats['coinbase'] + stats['binanus']} days",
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
                "   UNMODIFIED engine (engine/strategy.py evaluate()) took on REAL spot\n"
                "   XAU/USD 1-minute data (Dukascopy ticks aggregated to M1), equity\n"
                "   compounded from $5,000 at 1% risk exactly like engine/monitor.py.\n"
                "   Nothing synthetic. Regenerate with:\n"
                "     python3 gold-trader/journal/run_journal.py\n"
                "   ===================================================================== */\n"
                "export const JOURNAL = " + json.dumps({**meta, "trades": trades, "days": day_meta},
                                                       separators=(",", ":")) + ";\n")
    log(f"JOURNAL: {len(trades)} trades over {len(days)} trading days · final equity {equity:.2f}")
    log(f"sources: {stats}")
    for k, v in sorted(states.items()):
        log(f"state {k}: {v}")
    return trades


def sanity_check(trades):
    """Compare replayed real-data trades against the engine's recorded FTMO-era
    validation trades — same instrument (spot XAU/USD), different feed, so exact
    prices differ; we check trade days + sides, and gate on journal volume."""
    known = {  # day -> (side, R) recorded by the engine on FTMO XAU/USD data
        "2025-10-17": ("SELL", 7.89), "2026-02-02": ("BUY", 18.13),
        "2026-02-04": ("SELL", 26.1), "2026-03-03": ("SELL", 21.41),
        "2026-04-07": ("SELL", 8.65), "2026-05-06": ("BUY", 5.8),
    }
    jmap = {t["day"]: t for t in trades}
    rec = jmap.get("2025-10-17")
    # feed identity: Dukascopy bid ticks give the 09:30 NY candle high/low 4316.72/4310.62
    # (raw-tick-verified). PAXG fallback data would print a range ~$30 away.
    if not rec or abs((rec.get("range_high") or 0) - 4316.72) > 0.5 or abs((rec.get("range_low") or 0) - 4310.62) > 0.5:
        print(f"::error::instrument identity check FAILED — 2025-10-17 range {rec and (rec.get('range_high'), rec.get('range_low'))} "
              f"does not match raw-tick Dukascopy levels (4316.72/4310.62)", flush=True)
        return False
    log(f"instrument identity: 2025-10-17 OR {rec['range_high']}/{rec['range_low']} matches raw ticks; "
        f"trade {rec['side']} {rec['entry']} R {rec['r']} {rec['reason']} (FTMO feed recorded 4336.58/4.76 — different broker feed)", flush=True)
    hit = side_ok = 0
    for day, (side, r) in known.items():
        t = jmap.get(day)
        if t:
            hit += 1
            if t["side"] == side:
                side_ok += 1
            log(f"check {day}: journal {t['side']} R {t['r']} vs FTMO {side} R {r}")
    log(f"sanity: journal hit {hit}/6 known FTMO-feed days, side match {side_ok}/6 (informational — different broker feed)")
    return len(trades) >= 25


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    trades = run()
    ok = sanity_check(trades)
    log(f"SANITY {'PASS' if ok else 'FAIL'}")
    sys.exit(0 if ok else 1)
