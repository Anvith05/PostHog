#!/usr/bin/env python3
"""
research/asian/run_asian_research.py — verify the NY 09:30 ORB strategy on the
ASIAN session, and backtest a 5-minute Order Block + multi-timeframe-confluence
strategy after the Asian open. Research output only — the website is NOT touched.

Data: REAL spot XAU/USD — Dukascopy tick quotes (Touhid-HZ/xauusd-tick-data-2025
& -2026, MIT license), aggregated to bid-side M1 (same pipeline as the journal).

Session definition (GMT basis — Dukascopy stamps are UTC, so no DST issues):
  Asian open = 00:00 GMT (Tokyo 09:00)     Asian close = 08:00 GMT (London open)
  BT1 anchors: RANGE_MIN=0, ENTRY_END_MIN=29, EXIT_MIN=480 (mirrors NY 570/599/960)
  BT2 window : OB signals/fills 00:05-06:30 GMT, hard flat 08:00 GMT

Both strategies reuse the engine's cost/risk model: spread 0.45 (+0.80
sensitivity) + commission 0.06 $/oz round trip, risk 1% of equity, min 1 oz,
15x leverage @ 90% margin cap, stop-first same-candle fills, 1:3 RR, equity
compounded from $5,000 exactly like engine/monitor.py.

Outputs -> gold-trader/research/out/asian/:
  report.md, orb.json (run summaries), orb_trades.json, ob_trades.json, states.json
Run: python3 gold-trader/research/asian/run_asian_research.py
"""
import bisect
import gzip as _gzipmod
import io as _iomod
import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(REPO, "gold-trader"))   # -> gold-trader/engine
from engine.strategy import StrategyConfig, evaluate, position_size  # noqa: E402
import engine.strategy as S                             # noqa: E402

NY = ZoneInfo("America/New_York")
CACHE = "/tmp/goldbt-asia/m1"
OUTD = os.path.join(REPO, "gold-trader", "research", "out", "asian")
WEEKS = [(2025, w) for w in range(1, 54)] + [(2026, w) for w in range(1, 23)]
WINDOW_START, WINDOW_END = date(2025, 1, 1), date(2026, 5, 31)
T0 = time.time()
UA = {"User-Agent": "Mozilla/5.0 journal-builder/1.0"}


def log(m, lvl="notice"):
    print(f"::{lvl}::{m}", flush=True)


# ------------------------------ data pipeline ------------------------------
def week_fp(y, w):
    return os.path.join(CACHE, f"m1-{y}-w{w:02d}.parquet")


def fetch_week(y, w):
    fp = week_fp(y, w)
    if os.path.exists(fp) and os.path.getsize(fp) > 50_000:
        return 1
    repo = "Touhid-HZ/xauusd-tick-data-2025" if y == 2025 else "Touhid-HZ/xauusd-tick-data-2026"
    url = f"https://raw.githubusercontent.com/{repo}/main/data/tick/XAUUSD_{y}_w{w:02d}.csv.gz"
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=240) as r:
                raw = r.read()
            if len(raw) > 100_000:
                os.makedirs(CACHE, exist_ok=True)
                gz = fp + ".gz"
                with open(gz, "wb") as f:
                    f.write(raw)
                parts = []
                for ch in pd.read_csv(gz, usecols=["timestamp", "bid"], compression="gzip",
                                      chunksize=2_500_000):
                    ts = pd.to_datetime(ch["timestamp"], format="%Y-%m-%d %H:%M:%S.%f", utc=True)
                    # epoch MINUTES, resolution-independent (pandas 3 may parse as [us] not [ns])
                    m = ((ts - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(minutes=1)).astype("int64")
                    parts.append(ch["bid"].groupby(m).agg(["first", "max", "min", "last"]))
                g = pd.concat(parts).groupby(level=0).agg(
                    {"first": "first", "max": "max", "min": "min", "last": "last"})
                g.columns = ["open", "high", "low", "close"]
                g.reset_index().to_parquet(fp, index=False)
                os.remove(gz)
                return 1
        except Exception as e:
            if attempt == 3:
                log(f"week {y}-w{w:02d} failed: {type(e).__name__} {str(e)[:80]}", "warning")
            time.sleep(1.5)
    return 0


def build_cache():
    todo = [(y, w) for (y, w) in WEEKS
            if not (os.path.exists(week_fp(y, w)) and os.path.getsize(week_fp(y, w)) > 50_000)]
    log(f"dataset: {len(WEEKS) - len(todo)}/{len(WEEKS)} weeks cached · {len(todo)} to fetch")
    with ThreadPoolExecutor(max_workers=8) as ex:
        got = list(ex.map(lambda x: fetch_week(*x), todo))
    ok = sum(got)
    log(f"dataset ready: {ok}/{len(WEEKS)} weeks · {time.time() - T0:.0f}s")
    return ok == len(WEEKS)


def load_asian_days():
    """{iso_date: [(minute_gmt, o, h, l, c)]} for 00:00-08:30 GMT on GMT weekdays."""
    days = {}
    for (y, w) in WEEKS:
        fp = week_fp(y, w)
        if not os.path.exists(fp):
            continue
        g = pd.read_parquet(fp)
        g.columns = ["emin", "open", "high", "low", "close"]   # positional: col 0 = UTC minute bucket
        g = g[g["emin"] % 1440 <= 510]
        for emin, o, h, lo, c in g.itertuples(index=False):
            d = datetime.fromtimestamp(emin * 60, timezone.utc)
            if d.weekday() >= 5:
                continue
            days.setdefault(d.date().isoformat(), []).append(
                (d.hour * 60 + d.minute, float(o), float(h), float(lo), float(c)))
    for v in days.values():
        v.sort(key=lambda r: r[0])
    return days


# -------------------- HTF bias index (H1 + H4 EMA20) --------------------
class HTFBias:
    """Precomputed H1/H4 close + EMA20 sequences over the whole dataset.
    Queries use completed candles only; returns +1/-1/0 (both agree / else)."""

    def __init__(self, days):
        emins, closes = [], []
        for iso in sorted(days):
            for m, o, h, lo, c in days[iso]:
                emins.append(self._em(iso, m))
                closes.append(c)
        self.keys, self.closes = emins, closes
        self.h1 = self._tf(60)
        self.h4 = self._tf(240)

    @staticmethod
    def _em(iso, m):
        d = datetime.fromisoformat(iso + "T00:00+00:00")
        return int(d.timestamp() // 60) + m

    def _tf(self, span):
        buckets = {}
        for k, c in zip(self.keys, self.closes):
            buckets[k // span] = c            # last M1 close of each bucket
        keys = sorted(buckets)
        closes = [buckets[k] for k in keys]
        n = 20
        emas = []
        if len(closes) >= n:
            e = sum(closes[:n]) / n
            emas = [None] * (n - 1) + [e]
            k_ = 2 / (n + 1)
            for c in closes[n:]:
                e = c * k_ + e * (1 - k_)
                emas.append(e)
        return {"keys": keys, "closes": closes, "emas": emas}

    def at(self, iso, minute):
        """Bias from the most recent COMPLETED H1 and H4 candles."""
        t = self._em(iso, minute)
        out = {}
        for name, span in (("h1", 60), ("h4", 240)):
            tf = self.h1 if name == "h1" else self.h4
            # last bucket id <= target  →  always a COMPLETED candle (never the live one)
            j = bisect.bisect_right(tf["keys"], (t - span) // span) - 1
            if j < 0 or j >= len(tf["emas"]) or tf["emas"][j] is None:
                return 0
            out[name] = tf["closes"][j] - tf["emas"][j]
        if out["h1"] > 0 and out["h4"] > 0:
            return 1
        if out["h1"] < 0 and out["h4"] < 0:
            return -1
        return 0


# --------------------- BT1: SAME strategy, Asian anchor ---------------------
def bt_asian_orb(days, min_range_x=10.0, spread=0.45, exit_min=480):
    """engine.evaluate() with ONLY the session-anchor constants re-anchored;
    every rule, filter, cost and sizing formula is the unmodified code."""
    S.RANGE_MIN, S.ENTRY_END_MIN, S.EXIT_MIN = 0, 29, exit_min
    equity, trades, states = 5000.0, [], {}
    d = WINDOW_START
    while d <= WINDOW_END:
        iso = d.isoformat()
        rows = days.get(iso, [])
        rb0 = next((r for r in rows if r[0] == 0), None)
        cs = [{"minute": m, "open": o, "high": h, "low": lo, "close": c}
              for m, o, h, lo, c in rows if m <= exit_min]
        if rb0 is None or len(cs) < exit_min - 60:
            states["NO_DATA"] = states.get("NO_DATA", 0) + 1
            d += timedelta(days=1)
            continue
        cfg = StrategyConfig()
        cfg.equity, cfg.price = equity, rb0[1]
        cfg.min_range_spread_x, cfg.spread = min_range_x, spread
        res = evaluate(cs, cfg)
        st = res["state"]
        states[st] = states.get(st, 0) + 1
        if st == "TRADED" and res.get("position"):
            p = res["position"]
            equity += p["net_usd"]
            trades.append({
                "day": iso, "side": "BUY" if p["direction"] == 1 else "SELL",
                "entry": round(p["entry"], 2), "stop": round(p["stop"], 2),
                "target": round(p["target"], 2), "exit_px": round(p["exit_px"], 2),
                "reason": p["reason"], "r": round(p["R"], 2),
                "pnl_usd": round(p["net_usd"], 2), "oz": p["oz"],
                "equity_after": round(equity, 2),
                "range_high": res.get("range_high"), "range_low": res.get("range_low"),
                "fill_min": p["fill_min"], "exit_min": p["exit_min"],
            })
        d += timedelta(days=1)
    return {"mode": f"filter {min_range_x:g}x spread ${spread:.2f}",
            "equity": round(equity, 2), "trades": trades, "states": states}


# ----------------- BT2: 5-min Order Block + MTF confluence -----------------
def m5_candles(rows):
    out = {}
    for m, o, h, lo, c in rows:
        b = m - m % 5
        if b not in out:
            out[b] = [o, h, lo, c]
        else:
            r = out[b]
            r[1] = max(r[1], h)
            r[2] = min(r[2], lo)
            r[3] = c
    return [[b] + out[b] for b in sorted(out)]      # [minute, o, h, l, c]


def bt_asian_ob(days, spread=0.45, r_min=1.5, entry_end=390, exit_min=480,
                max_day=3, zone_valid_min=90):
    """Mechanical Asian Order Block strategy:
      - after 00:00 GMT: a bearish M5 candle followed (within 2 candles) by an
        impulse closing above its high AND above the prior 12-candle high
        (break of structure) marks a bullish OB (mirror for bearish)
      - zone = OB candle body edge -> extreme; enter on the retrace into it
      - direction must match BOTH H1 and H4 EMA20 regimes (MTF confluence)
      - stop beyond the OB extreme +/- 0.05 buffer; target 3R; stop-first
        same-candle fills; zone expires after 90 min; hard flat 08:00 GMT;
        max 3 trades/day, one at a time"""
    bias_idx = HTFBias(days)
    equity, trades = 5000.0, []
    buf = 0.05
    d = WINDOW_START
    while d <= WINDOW_END:
        iso = d.isoformat()
        rows = days.get(iso, [])
        if len(rows) < 300:
            d += timedelta(days=1)
            continue
        five = m5_candles(rows)
        sigs, pos, n_open = [], None, 0
        for i, (m, o, h, lo, c) in enumerate(five):
            if 5 <= m <= entry_end and i >= 13:
                prior12 = five[i - 13:i - 1]
                hi12 = max(r[2] for r in prior12)
                lo12 = min(r[3] for r in prior12)
                for back in (1, 2):
                    ob = five[i - back]
                    if ob[4] < ob[1] and c > ob[2] and c > hi12:            # bullish OB
                        if not any(s["dir"] == 1 and abs(s["ob_min"] - ob[0]) < 15 for s in sigs):
                            sigs.append({"dir": 1, "ob_min": ob[0], "zone_hi": ob[1],
                                         "zone_lo": ob[3], "stop": ob[3] - buf,
                                         "impulse_min": m, "valid_to": m + zone_valid_min})
                    elif ob[4] > ob[1] and c < ob[3] and c < lo12:          # bearish OB
                        if not any(s["dir"] == -1 and abs(s["ob_min"] - ob[0]) < 15 for s in sigs):
                            sigs.append({"dir": -1, "ob_min": ob[0], "zone_hi": ob[2],
                                         "zone_lo": ob[4], "stop": ob[2] + buf,
                                         "impulse_min": m, "valid_to": m + zone_valid_min})
            sigs = [s for s in sigs if s["valid_to"] >= m]
            if pos is None and n_open < max_day and m <= entry_end and sigs:
                bias = bias_idx.at(iso, m)
                for s in list(sigs):
                    if bias != s["dir"]:
                        continue
                    if m <= s["impulse_min"]:
                        continue          # zone tradeable only AFTER the BOS candle closes (no look-ahead)
                    R = abs((s["zone_hi"] if s["dir"] == 1 else s["zone_lo"]) - s["stop"])
                    if R < r_min or R > 20:
                        sigs.remove(s)
                        continue
                    touched = lo <= s["zone_hi"] if s["dir"] == 1 else h >= s["zone_lo"]
                    broken = lo < s["zone_lo"] if s["dir"] == 1 else h > s["zone_hi"]
                    if broken:
                        sigs.remove(s)
                        continue
                    if touched:
                        entry = s["zone_hi"] if s["dir"] == 1 else s["zone_lo"]
                        pos = {"dir": s["dir"], "entry": entry, "stop": s["stop"],
                               "target": entry + s["dir"] * 3 * R, "R": R,
                               "fill_min": m, "ob_min": s["ob_min"]}
                        sigs.remove(s)
                        # stop-first on the entry candle itself
                        if (pos["dir"] == 1 and lo <= pos["stop"]) or (pos["dir"] == -1 and h >= pos["stop"]):
                            hold = {"eq": equity}
                            _close(hold, pos, -1.0, m, pos["stop"], "stop", spread, trades, iso)
                            equity = hold["eq"]
                            pos = None
                            n_open += 1
                        break
            if pos is not None:
                hit_stop = lo <= pos["stop"] if pos["dir"] == 1 else h >= pos["stop"]
                hit_tgt = h >= pos["target"] if pos["dir"] == 1 else lo <= pos["target"]
                if hit_stop:
                    pnl_R, xm, xpx, reason = -1.0, m, pos["stop"], "stop"
                elif hit_tgt:
                    pnl_R, xm, xpx, reason = 3.0, m, pos["target"], "target"
                elif m >= exit_min:
                    pnl_R, xm, xpx, reason = (c - pos["entry"]) * pos["dir"] / pos["R"], m, c, "time"
                else:
                    continue
                hold = {"eq": equity}
                _close(hold, pos, pnl_R, xm, xpx, reason, spread, trades, iso)
                equity = hold["eq"]
                pos = None
                n_open += 1
            if n_open >= max_day and pos is None:
                break
        d += timedelta(days=1)
    return {"mode": f"OB spread ${spread:.2f}", "equity": round(equity, 2), "trades": trades}


def _close(hold, pos, pnl_R, xm, xpx, reason, spread, trades, iso=""):
    cfg = StrategyConfig()
    cfg.equity, cfg.price = hold["eq"], pos["entry"]
    oz = position_size(pos["R"], cfg)
    net = round(pnl_R * pos["R"] * oz - (spread + 0.06) * oz, 2)
    hold["eq"] = round(hold["eq"] + net, 2)
    trades.append({"day": iso, "side": "BUY" if pos["dir"] == 1 else "SELL",
                   "entry": round(pos["entry"], 2), "stop": round(pos["stop"], 2),
                   "target": round(pos["target"], 2), "exit_px": round(xpx, 2),
                   "reason": reason, "r": round(pos["R"], 2), "pnl_usd": net,
                   "oz": oz, "equity_after": hold["eq"],
                   "fill_min": pos["fill_min"], "exit_min": xm, "ob_min": pos.get("ob_min")})


def stats_of(trades, base=5000.0):
    n = len(trades)
    wins = [t for t in trades if t["pnl_usd"] > 0]
    losses = [t for t in trades if t["pnl_usd"] <= 0]
    gw = sum(t["pnl_usd"] for t in wins)
    gl = abs(sum(t["pnl_usd"] for t in losses))
    pnl = sum(t["pnl_usd"] for t in trades)
    eq, peak, dd = base, base, 0.0
    for t in trades:
        eq += t["pnl_usd"]
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    rs = [t["pnl_usd"] / (t["r"] * t["oz"]) for t in trades if t["r"] and t["oz"]]
    months = {}
    for t in trades:
        months[t["day"][:7]] = months.get(t["day"][:7], 0) + t["pnl_usd"]
    return {"n": n, "wins": len(wins), "losses": len(losses),
            "winRate": round(100 * len(wins) / n, 1) if n else None,
            "pnl": round(pnl, 2), "pf": round(gw / gl, 2) if gl else None,
            "totalR": round(sum(rs), 1), "avgR": round(sum(rs) / len(rs), 2) if rs else None,
            "maxDD": round(dd, 2), "equity": round(base + pnl, 2),
            "months": len(months), "posMonths": sum(1 for v in months.values() if v > 0)}


# ------------------------------- NY sanity -------------------------------
def sanity_ny(week_file, want_day):
    """Reproduce a journal-recorded NY trade from this data pipeline."""
    if not os.path.exists(week_file):
        return "SKIPPED (week file missing)"
    g = pd.read_parquet(week_file)
    g.columns = ["emin", "open", "high", "low", "close"]       # positional: col 0 = UTC minute bucket
    rows = []
    for emin, o, h, lo, c in g.itertuples(index=False):
        dt = datetime.fromtimestamp(emin * 60, timezone.utc)
        if dt.date().isoformat() == want_day:
            ny = dt.astimezone(NY)
            rows.append((ny.hour * 60 + ny.minute, float(o), float(h), float(lo), float(c)))
    cs = [{"minute": m, "open": o, "high": h, "low": lo, "close": c}
          for m, o, h, lo, c in sorted(rows) if 570 <= m <= 960]
    if len(cs) < 380:
        return f"SKIPPED (thin day, {len(cs)} candles)"
    S.RANGE_MIN, S.ENTRY_END_MIN, S.EXIT_MIN = 570, 599, 960
    cfg = StrategyConfig()
    cfg.price = cs[0]["open"]
    res = evaluate(cs, cfg)
    p = res.get("position")
    if not p:
        return f"not traded on this pipeline (state {res['state']})"
    side = "BUY" if p["direction"] == 1 else "SELL"
    return (f"{side} entry {p['entry']:.2f} stop {p['stop']:.2f} R {p['R']:.2f} "
            f"exit {p['reason']} {p['exit_px']:.2f} pnl {p['net_usd']:.2f} "
            f"[journal 2025-10-17: SELL entry 4336.58 stop 4344.75 R 4.76 target exit 4283.19 +137.70]")


# -------------------- cross-check vs the journal day candles --------------------
def crosscheck_journal_day(asian_days, journal_path, want_day):
    """Compare this pipeline's M1 candles with the journal's committed day file
    (REAL same ticks, independent aggregation) — and evaluate the JOURNAL's own
    candles to see which pipeline reproduces the recorded trade."""
    try:
        txt = open(journal_path).read()
        j = json.loads(txt.split("export const DAY = ", 1)[1].rstrip().rstrip(";"))
    except Exception as e:
        return f"journal day file unavailable ({e})"
    jc = j["candles"]
    if not jc or jc[0].get("day") != want_day:
        return f"journal day file is for {jc[0].get('day') if jc else '??'} — skip"
    # research candles for that NY day: from the cached M1 of the ISO week
    y, w, _ = date.fromisoformat(want_day).isocalendar()
    fp = week_fp(y, w)
    if not os.path.exists(fp):
        return "week file missing"
    g = pd.read_parquet(fp)
    g.columns = ["emin", "open", "high", "low", "close"]
    rows = []
    for emin, o, h, lo, c in g.itertuples(index=False):
        d = datetime.fromtimestamp(emin * 60, NY)
        if d.date().isoformat() == want_day:
            rows.append((d.hour * 60 + d.minute, o, h, lo, c))
    rows.sort()
    rmap = {m: (o, h, lo, c) for m, o, h, lo, c in rows}
    diffs = []
    for c in jc:
        rr = rmap.get(c["minute"])
        if rr:
            diffs.append(max(abs(rr[0] - c["open"]), abs(rr[1] - c["high"]),
                             abs(rr[2] - c["low"]), abs(rr[3] - c["close"])))
    # GROUND TRUTH: raw-tick values for exact minutes, no pandas groupby at all
    import urllib.request as _u
    _repo = "Touhid-HZ/xauusd-tick-data-2025"
    _url = f"https://raw.githubusercontent.com/{_repo}/main/data/tick/XAUUSD_{y}_w{w:02d}.csv.gz"
    _probes = {f"Oct{d}:{h}h": f"2025-10-{d} {h}:00:" for d in ("15", "16", "17", "20") for h in ("13", "15", "17", "19")}
    _gt = []
    try:
        _req = _u.Request(_url, headers=UA)
        with _u.urlopen(_req, timeout=240) as _r:
            _raw = _r.read()
        with _gzipmod.open(_iomod.BytesIO(_raw), "rt") as _f:
            _head = _f.readline().strip()
            _lines = {}
            for _line in _f:
                for _tag, _pref in _probes.items():
                    if _line.startswith(_pref):
                        _lines.setdefault(_tag, []).append(float(_line.split(",")[2]))   # bid
        for _tag, _pref in _probes.items():
            _t = _lines.get(_tag, [])
            _gt.append(f"{_tag}: " + (f"o={_t[0]:.2f}" if _t else "none"))
        _gt = ("RAW TICKS opens — " + " · ".join(_gt) +
               " · journal candles(o) @NY540/600/660/720/780: " +
               ",".join(str(next((c["open"] for c in jc if c["minute"] == mm), None)) for mm in (540, 600, 660, 720, 780)))
    except Exception as _e:
        _gt = f"RAW TICKS probe failed: {type(_e).__name__} {str(_e)[:80]}"
    _rc540 = rmap.get(540)                      # research candle at NY minute 540 (09:00 NY)
    _rc570 = rmap.get(570)                      # research candle at NY minute 570 (09:30 NY)
    base = (f"{_gt} · research M1 @09:00NY {tuple(round(x,2) for x in _rc540) if _rc540 else None} "
            f"@09:30NY {tuple(round(x,2) for x in _rc570) if _rc570 else None} · "
            f"journal @09:00NY {tuple(round(c['open'],2) for c in jc[:1])} · "
            f"pandas {pd.__version__}")
    base = base + (f" · overlap {len(diffs)}/{len(jc)} journal candles")
    if diffs:
        base += f" · max price diff {max(diffs):.2f} · mean {sum(diffs)/len(diffs):.3f}"
    if diffs:
        base += f" · max price diff {max(diffs):.2f} · mean {sum(diffs)/len(diffs):.3f}"
    # evaluate the JOURNAL's own candles (exact recorded-pipeline data)
    cs = [{"minute": c["minute"], "open": c["open"], "high": c["high"],
           "low": c["low"], "close": c["close"]} for c in jc if 570 <= c["minute"] <= 960]
    S.RANGE_MIN, S.ENTRY_END_MIN, S.EXIT_MIN = 570, 599, 960
    cfg = StrategyConfig(); cfg.price = cs[0]["open"]
    res = evaluate(cs, cfg)
    p = res.get("position")
    if p:
        base += (f" · journal candles → {('BUY' if p['direction']==1 else 'SELL')} "
                 f"entry {p['entry']:.2f} R {p['R']:.2f} {p['reason']} "
                 f"[recorded: SELL entry 4336.58 R 4.76]")
    else:
        base += f" · journal candles → {res['state']}"
    return base


# ------------------------------- reporting -------------------------------
def tbl(entries):
    out = ["| run | trades | WR | PF | net P&L | total R | avg R | maxDD | final equity |",
           "|---|---|---|---|---|---|---|---|---|"]
    for e in entries:
        s = e["stats"]
        out.append(f"| {e['mode']} | {s['n']} | {s['winRate']}% | {s['pf']} | ${s['pnl']} | "
                   f"{s['totalR']} | {s['avgR']} | ${s['maxDD']} | ${s['equity']} |")
    return out


def main():
    os.makedirs(OUTD, exist_ok=True)
    full = build_cache()
    asian = load_asian_days()
    log(f"loaded {len(asian)} GMT weekdays · 00:00-08:30 GMT M1")

    # NY sanity: journal day 2025-10-17 lives in ISO week 42 of 2025
    y, w, _ = date(2025, 10, 17).isocalendar()
    sn = sanity_ny(week_fp(y, w), "2025-10-17")
    log(f"NY sanity on this pipeline: {sn}")
    cc = crosscheck_journal_day(
        asian, os.path.join(REPO, "gold-trader", "vercel-app", "js", "journal", "day-2025-10-17.js"),
        "2025-10-17")
    log(f"cross-check vs journal day candles: {cc}")

    orb_runs = []
    for x, sp in ((10, 0.45), (6, 0.45), (4, 0.45), (3, 0.45), (3, 0.80)):
        r = bt_asian_orb(asian, min_range_x=x, spread=sp)
        orb_runs.append({**r, "stats": stats_of(r["trades"])})
        log(f"ORB {x}x/${sp}: {orb_runs[-1]['stats']}")
    ob_runs = []
    for sp in (0.45, 0.80):
        r = bt_asian_ob(asian, spread=sp)
        ob_runs.append({**r, "stats": stats_of(r["trades"])})
        log(f"OB ${sp}: {ob_runs[-1]['stats']}")

    with open(os.path.join(OUTD, "orb.json"), "w") as f:
        json.dump([{**e, "trades": []} for e in orb_runs], f, indent=1)
    with open(os.path.join(OUTD, "orb_trades.json"), "w") as f:
        json.dump(orb_runs[0]["trades"], f, indent=1)
    with open(os.path.join(OUTD, "ob_trades.json"), "w") as f:
        json.dump(ob_runs[0]["trades"], f, indent=1)
    with open(os.path.join(OUTD, "states.json"), "w") as f:
        json.dump(orb_runs[0]["states"], f, indent=1)

    rep = ["# Asian-session research — engine rules on real XAU/USD (Dukascopy bid ticks → M1)",
           "",
           f"Window {WINDOW_START} → {WINDOW_END} · {len(asian)} GMT weekdays · Asian session 00:00–08:00 GMT",
           "Engine: unmodified rules/costs (spread + $0.06 commission, 1% risk, 1:3, stop-first); equity from $5,000",
           f"NY sanity check on this data pipeline: {sn}",
           f"Dataset complete: {full}", "",
           "## BT1 — the SAME strategy anchored to the Asian open (00:00 GMT candle)",
           "Range = 00:00 GMT candle · confirm 00:01–00:29 GMT · order life 30 min · hard flat 08:00 GMT.", ""]
    rep += tbl(orb_runs)
    rep += ["", "## BT2 — 5-min Order Block + H1/H4 EMA20 confluence after the Asian open",
            "Bullish OB = bearish M5 candle + impulse closing above it and the prior-12 high; zone retrace entry "
            "only after the BOS candle closes; stop beyond OB ±0.05; target 3R; R ≥ 1.5; zone expiry 90 min; "
            "max 3/day; hard flat 08:00 GMT.", ""]
    rep += tbl(ob_runs)
    rep += ["", "## Baselines (NY session, same engine, for comparison)", "",
            "| strategy | trades | WR | PF | net | final equity |", "|---|---|---|---|---|---|",
            "| NY 09:30 ORB — 17-month tick re-run (journal) | 50 | 38.0% | 1.58 | +$952.61 | $5,952.61 |",
            "| NY 09:30 ORB — original FTMO study | 85 | 42.4% | 1.82 | +51.5R | — |"]
    with open(os.path.join(OUTD, "report.md"), "w") as f:
        f.write("\n".join(rep))
    log("research output written to research/out/asian/")
    log(f"ORB main: {orb_runs[0]['stats']}")
    log(f"OB main: {ob_runs[0]['stats']}")


if __name__ == "__main__":
    main()
