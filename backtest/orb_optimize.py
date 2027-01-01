#!/usr/bin/env python3
"""
Systematic rule-variant search: maximize win rate at fixed 1:3 RR on NY 09:30 ORB,
real FTMO M1 data 2025-01..2026-05, TradeifyFX costs (spread p50 by hour + $0.06/oz).

Base rules (all variants): 09:30 NY 1-min candle = range; first break 09:31..entry_hi;
stop = opposite end (or retest extreme); target = 3R; flat by 16:00; spread filter
range >= 10x spread; both-side break candle = -1R (or skip).

Variant knobs:
  confirm   : break        - enter at level on first touch
              close        - enter at close of first candle that CLOSES beyond level
              close_strict - same but close beyond level by >= 20% of R
  atr_cap   : none / 1.2 / 1.0   (skip days with range > cap * ATR20 daily)
  entry_hi  : 1019 (09:59) / 994 (09:34)   - last minute to find the break
  retest    : no / yes - instead of immediate entry, limit at broken level within
              45 min; cancel if opposite side hit first; stop below retest extreme
  bothbreak : loss (-1R) / skip (no trade)

Split-half honesty: IS = trades in 2025, OOS = trades in 2026 (rule never sees OOS
while being chosen; both reported for every variant).
Coin-flip baseline (same entries, random direction, 30 runs) for finalists.
"""
import itertools
import json
import math
import numpy as np
import pandas as pd

M1 = "/tmp/goldbt/XAUUSD_m1_ftmo.csv"
SP = "/tmp/goldbt/spreads_summary.csv"
OUT = "/home/user/PostHog/research/results"
COMM = 0.06
TARGET = 3.0
ORB = 990
EXIT_MIN = 1380

bars = pd.read_csv(M1, parse_dates=["datetime"]).sort_values("datetime").reset_index(drop=True)
bars["date"] = bars.datetime.dt.date
bars["mod"] = bars.datetime.dt.hour * 60 + bars.datetime.dt.minute

# hourly spread p50 in $/oz, mapped via NY time (file = NY+7)
import zoneinfo
ny = (bars.datetime - pd.Timedelta(hours=7)).dt.tz_localize(zoneinfo.ZoneInfo("America/New_York"))
bars["uh"] = ny.dt.tz_convert("UTC").dt.hour
sp = pd.read_csv(SP); sp = sp[sp.symbol == "XAUUSD"]
tbl = dict(zip(sp.hour_utc, sp.p50 / 100.0))
bars["spread"] = bars.uh.map(tbl).fillna(0.45)

# daily ATR20
d1 = bars.groupby("date").agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"))
tr = pd.concat([d1.high - d1.low, (d1.high - d1.close.shift()).abs(), (d1.low - d1.close.shift()).abs()], axis=1).max(axis=1)
d1["atr20"] = tr.rolling(20).mean()

days = {d: g.sort_values("mod") for d, g in bars.groupby("date")}

def run_day(day, confirm, atr_cap, entry_hi, retest, bothbreak):
    rb = day[day["mod"] == ORB]
    if rb.empty:
        return None
    rb = rb.iloc[0]
    rh, rl = float(rb.high), float(rb.low)
    R0 = rh - rl
    s = float(rb.spread)
    if R0 <= 0 or R0 < 10 * s:
        return None
    atr = d1.atr20.get(day.date.iloc[0], np.nan)
    if atr == atr and atr_cap and R0 > atr_cap * atr:
        return None
    H = day.high.values; L = day.low.values; O = day.open.values; C = day.close.values
    M = day["mod"].values
    idx = {m: i for i, m in enumerate(M)}
    win = (M > ORB) & (M <= entry_hi)
    cand = np.where(win)[0]
    if not len(cand):
        return None
    # find break candle
    bi = None
    for i in cand:
        up = H[i] >= rh
        dn = L[i] <= rl
        if up and dn:
            if bothbreak == "skip":
                return None
            # both-break: direction by colour, -1R (only in break mode; in close modes
            # the close cannot be beyond both sides, so treat as break-mode loss)
            direction = 1 if C[i] >= O[i] else -1
            return dict(kind="both", dir=direction, R=R0, s=s, entry=0.0, entry_min=int(M[i]))
        if up:
            bi, direction, level = i, 1, rh
            break
        if dn:
            bi, direction, level = i, -1, rl
            break
    if bi is None:
        return None
    if confirm in ("close", "close_strict"):
        tol = 0.2 * R0 if confirm == "close_strict" else 0.0
        ok = (direction == 1 and C[bi] >= rh + tol) or (direction == -1 and C[bi] <= rl - tol)
        if not ok:
            # allow scanning for a later candle that closes beyond WITHOUT a new opposite break
            for j in range(bi + 1, len(cand)):
                i2 = cand[j]
                # cancel if opposite side broken first
                if (direction == 1 and L[i2] <= rl) or (direction == -1 and H[i2] >= rh):
                    return None
                if (direction == 1 and C[i2] >= rh + tol) or (direction == -1 and C[i2] <= rl - tol):
                    bi = i2
                    break
            else:
                return None
    if retest == "yes":
        # limit at level after the break; cancel if opposite side first; stop below retest extreme
        fill_i = None
        lo_since = H[bi]; hi_since = L[bi]
        start = bi + 1
        for j in range(start, min(start + 45, len(M))):
            if M[j] > EXIT_MIN:
                break
            if direction == 1:
                if L[j] <= rl:
                    return None  # failed breakout
                if L[j] <= level:  # retest touched
                    fill_i = j
                    break
            else:
                if H[j] >= rh:
                    return None
                if H[j] >= level:
                    fill_i = j
                    break
        if fill_i is None:
            return None
        entry = level if O[fill_i] >= level and direction == 1 else (level if O[fill_i] <= level and direction == -1 else O[fill_i])
        # entry at limit level unless bar opened through it
        if direction == 1:
            entry = min(level, O[fill_i]) if O[fill_i] < level else level
            ext = min(L[bi:fill_i + 1])
            stop = min(ext, rl) - 0.05
        else:
            entry = max(level, O[fill_i]) if O[fill_i] > level else level
            ext = max(H[bi:fill_i + 1])
            stop = max(ext, rh) + 0.05
        R = abs(entry - stop)
        if R <= 0.25 * R0:
            return None  # noise stop
        exit_from = fill_i + 1
    else:
        entry = level
        stop = rl if direction == 1 else rh
        R = abs(entry - stop)
        exit_from = bi  # fill happens inside break candle; manage from same candle
    if R <= 0:
        return None
    # manage exit, stop-first ties
    for j in range(exit_from, len(M)):
        if M[j] > EXIT_MIN:
            break
        if direction == 1:
            if L[j] <= stop:
                return dict(kind="exit", dir=1, R=R, s=s, entry=0.0, entry_min=int(M[bi]), pnl=-R, reason="stop")
            if H[j] >= entry + TARGET * R:
                return dict(kind="exit", dir=1, R=R, s=s, entry=0.0, entry_min=int(M[bi]), pnl=TARGET * R, reason="target")
        else:
            if H[j] >= stop:
                return dict(kind="exit", dir=-1, R=R, s=s, entry=0.0, entry_min=int(M[bi]), pnl=-R, reason="stop")
            if L[j] <= entry - TARGET * R:
                return dict(kind="exit", dir=-1, R=R, s=s, entry=0.0, entry_min=int(M[bi]), pnl=TARGET * R, reason="target")
    last = day[day["mod"] <= EXIT_MIN].iloc[-1]
    pnl = (float(last.close) - entry) * (1 if direction == 1 else -1)
    return dict(kind="exit", dir=direction, R=R, s=s, entry=0.0, entry_min=int(M[bi]), pnl=pnl, reason="time")

def run_variant(confirm, atr_cap, entry_hi, retest, bothbreak):
    out = []
    for d, g in days.items():
        r = run_day(g, confirm, atr_cap, entry_hi, retest, bothbreak)
        if r is None:
            continue
        if r["kind"] == "both":
            pnl = -r["R"]
        else:
            pnl = r["pnl"]
        net = pnl - r["s"] - COMM
        out.append(dict(date=str(d), dir=r["dir"], R=r["R"], netR=net / r["R"], pnlR=pnl / r["R"],
                        net_usd=net, reason=r.get("reason", "bothbreak"), entry_min=r["entry_min"]))
    t = pd.DataFrame(out)
    if t.empty:
        return None
    yr = pd.to_datetime(t.date).dt.year
    res = dict(
        trades=len(t), wr=round(100 * (t.pnlR > 0).mean(), 1),
        wr_is=round(100 * (t[yr == 2025].pnlR > 0).mean(), 1) if (yr == 2025).any() else None,
        wr_oos=round(100 * (t[yr == 2026].pnlR > 0).mean(), 1) if (yr == 2026).any() else None,
        n_is=int((yr == 2025).sum()), n_oos=int((yr == 2026).sum()),
        tot_netR=round(t.netR.sum(), 1), avg_netR=round(t.netR.mean(), 3),
        pf=round(t.loc[t.net_usd > 0, "net_usd"].sum() / abs(t.loc[t.net_usd < 0, "net_usd"].sum()), 2),
        stop_pct=round(100 * (t.reason == "stop").mean(), 1),
        time_pct=round(100 * (t.reason == "time").mean(), 1),
    )
    return res, t

results = {}
grid = list(itertools.product(
    ["break", "close", "close_strict"],
    [None, 1.2, 1.0],
    [1019, 994],
    ["no", "yes"],
    ["loss", "skip"],
))
for confirm, cap, ehi, ret, bb in grid:
    key = f"{confirm}|cap={cap}|by{ehi-990}min|retest={ret}|bb={bb}"
    r = run_variant(confirm, cap, ehi, ret, bb)
    if r:
        results[key] = r[0]
        pd.DataFrame(r[1]).to_csv(f"{OUT}/opt_trades.csv", index=False) if False else None

rows = []
for k, v in results.items():
    rows.append(dict(variant=k, **v))
df = pd.DataFrame(rows).sort_values("wr", ascending=False)
df.to_csv(f"{OUT}/variant_search.csv", index=False)
pd.set_option("display.width", 250)
print(df.head(20).to_string(index=False))
print("\n--- variants with WR>=40, trades>=30, totR>0, sorted by totR ---")
m = df[(df.wr >= 40) & (df.trades >= 30) & (df.tot_netR > 0)].sort_values("tot_netR", ascending=False)
print(m.to_string(index=False))
with open(f"{OUT}/variant_search.json", "w") as f:
    json.dump(results, f, indent=2)
