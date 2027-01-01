#!/usr/bin/env python3
"""
ORB rule search v2 — FILL-REALISTIC entry types only, target fixed 3R.
Every entry below can be physically executed in live trading:

  break_R100     : stop order at range level; stop = opposite end (R = range). [baseline]
  break_R50      : stop order at level; stop = range MIDPOINT (R = 0.5 x range; target closer).
  confirm_close  : after a candle CLOSES beyond level, market order at that close;
                   stop = opposite end of range (R = close - stop, larger).
  confirm_cont   : after a candle closes beyond level, stop order at that candle's
                   extreme (+0.05 buffer); stop = that candle's opposite extreme;
                   R = the confirming candle's height (tight). Order lives 30 min;
                   skip if opposite range side breaks first or no fill.
  confirm_retest : after close-confirm, LIMIT at level; fill only if price returns;
                   stop = min(level, lowest low since break) - 0.05 for longs.
All: range >= 10x spread, skip both-break first candles, exit 16:00, stop-first ties,
costs = hourly p50 spread + $0.06/oz commission, target = 3R exactly.
IS = 2025 trades, OOS = 2026 trades. Coin-flip baseline per variant (30 runs).
"""
import json
import math
import numpy as np
import pandas as pd
import zoneinfo

M1 = "/tmp/goldbt/XAUUSD_m1_ftmo.csv"
SP = "/tmp/goldbt/spreads_summary.csv"
OUT = "/home/user/PostHog/research/results"
COMM = 0.06
TARGET = 3.0
ORB = 990
ENTRY_HI = 1019
EXIT_MIN = 1380

bars = pd.read_csv(M1, parse_dates=["datetime"]).sort_values("datetime").reset_index(drop=True)
bars["date"] = bars.datetime.dt.date
bars["mod"] = bars.datetime.dt.hour * 60 + bars.datetime.dt.minute
ny = (bars.datetime - pd.Timedelta(hours=7)).dt.tz_localize(zoneinfo.ZoneInfo("America/New_York"))
bars["uh"] = ny.dt.tz_convert("UTC").dt.hour
sp = pd.read_csv(SP); sp = sp[sp.symbol == "XAUUSD"]
tbl = dict(zip(sp.hour_utc, sp.p50 / 100.0))
bars["spread"] = bars.uh.map(tbl).fillna(0.45)
days = {d: g.sort_values("mod") for d, g in bars.groupby("date")}

def run_day(day, mode):
    rb = day[day["mod"] == ORB]
    if rb.empty:
        return None
    rb = rb.iloc[0]
    rh, rl = float(rb.high), float(rb.low)
    R0 = rh - rl
    s = float(rb.spread)
    if R0 <= 0 or R0 < 10 * s:
        return None
    H = day.high.values; L = day.low.values; O = day.open.values; C = day.close.values
    M = day["mod"].values
    n = len(M)
    cand = np.where((M > ORB) & (M <= ENTRY_HI))[0]
    if not len(cand):
        return None
    # first crossing candle
    bi = None
    for i in cand:
        up = H[i] >= rh; dn = L[i] <= rl
        if up and dn:
            return None                      # both-break -> skip day
        if up:
            bi, direction, level = i, 1, rh
            break
        if dn:
            bi, direction, level = i, -1, rl
            break
    if bi is None:
        return None

    if mode.startswith("break"):
        frac = 1.0 if mode == "break_R100" else 0.5
        entry = level
        stop = rl if direction == 1 else rh if frac == 1.0 else None
        if frac == 0.5:
            mid = (rh + rl) / 2
            stop = mid if direction == 1 else mid
            # for shorts, stop = mid (tighter than rh)
        R = abs(entry - stop)
        exit_from = bi + 1  # fill occurs during candle bi at level; exits from next candle
        # stop-first within bi? entry at level; bi's other extreme is the stop -> would be instant
        # stop at level's opposite end is beyond bi's traverse by construction (bi broke level,
        # its low/high reached level). For R50 mid-stop, bi low could be <= mid for longs.
        if direction == 1 and L[bi] <= stop:
            return None if frac == 0.5 else None
        if direction == -1 and H[bi] >= stop:
            return None
        return manage(day, direction, entry, stop, R, s, exit_from, int(M[bi]))

    # --- confirmation-based modes: find first candle that CLOSES beyond level ---
    tol = 0.0
    ci = None
    for j in range(bi, n):
        if M[j] > ENTRY_HI:
            return None
        # cancel if opposite side broken before confirmation
        if j > bi and ((direction == 1 and L[j] <= rl) or (direction == -1 and H[j] >= rh)):
            return None
        if (direction == 1 and C[j] >= rh + tol) or (direction == -1 and C[j] <= rl - tol):
            ci = j
            break
    if ci is None:
        return None

    if mode == "confirm_close":
        entry = C[ci]
        stop = rl if direction == 1 else rh
        R = abs(entry - stop)
        return manage(day, direction, entry, stop, R, s, ci + 1, int(M[ci]))

    if mode == "confirm_cont":
        ext_hi = float(H[ci]); ext_lo = float(L[ci])
        if direction == 1:
            order = ext_hi + 0.05; stop = ext_lo - 0.05
        else:
            order = ext_lo - 0.05; stop = ext_hi + 0.05
        R = abs(order - stop)
        if R <= 0.3 * R0:
            return None
        filled = False
        for j in range(ci + 1, min(ci + 31, n)):
            if M[j] > ENTRY_HI:
                break
            if (direction == 1 and L[j] <= rl) or (direction == -1 and H[j] >= rh):
                return None
            if (direction == 1 and H[j] >= order) or (direction == -1 and L[j] <= order):
                entry = order if (direction == 1 and O[j] <= order) or (direction == -1 and O[j] >= order) else O[j]
                filled = True
                return manage(day, direction, entry, stop, R, s, j + 1, int(M[j]))
        if not filled:
            return None

    if mode == "confirm_retest":
        entry = level
        if direction == 1:
            stop = min(rl, float(L[bi:ci + 1].min())) - 0.05
        else:
            stop = max(rh, float(H[bi:ci + 1].max())) + 0.05
        R = abs(entry - stop)
        for j in range(ci + 1, min(ci + 46, n)):
            if M[j] > ENTRY_HI:
                return None
            if (direction == 1 and L[j] <= rl) or (direction == -1 and H[j] >= rh):
                return None
            if (direction == 1 and L[j] <= level) or (direction == -1 and H[j] >= level):
                return manage(day, direction, entry, stop, R, s, j + 1, int(M[j]))
        return None
    return None

def manage(day, direction, entry, stop, R, s, exit_from_i, entry_min):
    H = day.high.values; L = day.low.values; C = day.close.values; M = day["mod"].values
    n = len(M)
    pnl = None
    for j in range(exit_from_i, n):
        if M[j] > EXIT_MIN:
            break
        if direction == 1:
            if L[j] <= stop:
                pnl, reason = -R, "stop"
                break
            if H[j] >= entry + TARGET * R:
                pnl, reason = TARGET * R, "target"
                break
        else:
            if H[j] >= stop:
                pnl, reason = -R, "stop"
                break
            if L[j] <= entry - TARGET * R:
                pnl, reason = TARGET * R, "target"
                break
    if pnl is None:
        last_i = np.where(M <= EXIT_MIN)[0][-1]
        pnl = (C[last_i] - entry) * (1 if direction == 1 else -1)
        reason = "time"
    return dict(date=str(day.date.iloc[0]), dir=direction, entry=round(float(entry), 2),
                stop=round(float(stop), 2), R=round(float(R), 2), pnlR=pnl / R,
                netR=(pnl - s - COMM) / R, net_usd=pnl - s - COMM, reason=reason, entry_min=entry_min)

rows_all = {}
for mode in ["break_R100", "break_R50", "confirm_close", "confirm_cont", "confirm_retest"]:
    out = []
    for d, g in days.items():
        r = run_day(g, mode)
        if r:
            out.append(r)
    t = pd.DataFrame(out)
    yr = pd.to_datetime(t.date).dt.year
    res = dict(trades=len(t),
               wr=round(100 * (t.pnlR > 0).mean(), 1),
               wr_is=round(100 * (t[yr == 2025].pnlR > 0).mean(), 1),
               wr_oos=round(100 * (t[yr == 2026].pnlR > 0).mean(), 1),
               n_is=int((yr == 2025).sum()), n_oos=int((yr == 2026).sum()),
               tot_netR=round(t.netR.sum(), 1), avg_netR=round(t.netR.mean(), 3),
               pf=round(t.loc[t.net_usd > 0, "net_usd"].sum() / abs(t.loc[t.net_usd < 0, "net_usd"].sum()), 2),
               avg_R_usd=round(t.R.mean(), 2),
               reasons=t.reason.value_counts().to_dict())
    rows_all[mode] = res
    t.to_csv(f"{OUT}/v2_trades_{mode}.csv", index=False)

    # coin-flip baseline: same entries/R/dates, direction random
    rng = np.random.default_rng(11)
    tots, wrs = [], []
    for _ in range(30):
        tot = 0.0; w = 0
        for _, x in t.iterrows():
            d = pd.Timestamp(x.date).date(); day = days[d]
            direction = rng.integers(0, 2) * 2 - 1
            entry, R = x.entry, x.R
            stop = entry - direction * R
            tp = entry + direction * TARGET * R
            pnl = None
            after = day[day["mod"] > x.entry_min]
            for _, b in after.iterrows():
                if b["mod"] > EXIT_MIN:
                    break
                if direction == 1:
                    if b.low <= stop:
                        pnl = -R; break
                    if b.high >= tp:
                        pnl = TARGET * R; break
                else:
                    if b.high >= stop:
                        pnl = -R; break
                    if b.low <= tp:
                        pnl = TARGET * R; break
            if pnl is None:
                last = day[day["mod"] <= EXIT_MIN].iloc[-1]
                pnl = (float(last.close) - entry) * (1 if direction == 1 else -1)
            net = (pnl - x.spread - COMM) / R if "spread" in x else (pnl - 0.51 - COMM) / R
            tot += net
            w += pnl > 0
        tots.append(tot); wrs.append(100 * w / len(t))
    res["coinflip"] = dict(avg_wr=round(float(np.mean(wrs)), 1), avg_totR=round(float(np.mean(tots)), 1),
                           p10_totR=round(float(np.percentile(tots, 10)), 1),
                           p90_totR=round(float(np.percentile(tots, 90)), 1))

print(json.dumps(rows_all, indent=2))
json.dump(rows_all, open(f"{OUT}/v2_search.json", "w"), indent=2)
