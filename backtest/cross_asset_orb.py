#!/usr/bin/env python3
"""
confirm_cont ORB strategy on US Tech 100 (NAS100) and BTC/ETH — same rules as gold:
  09:30 NY 1-min candle = range; require range >= 10x spread; skip days where one
  candle breaks both sides; wait for first candle that CLOSES beyond level (within
  09:31-09:59); stop order at that candle's extreme (+buffer); stop at its opposite
  extreme; target = 3R; order lives 30 min; skip if opposite range side breaks;
  exit at 16:00 NY; stop-first ties. Costs: spread once per round trip + commission.
NAS100: HistData/Dukas built series (NY-naive index), spread 1.15 pts (2025) / 0.96 (2026),
        point value $1/lot, commission $0 base / $6 RT sensitivity.
Crypto: Bitfinex 1m candles (UTC ms), weekdays only, spread 0.02% (exchange) / 0.15%
        (retail CFD) of price, commission $6 RT per 1.0 coin, buffer $1.
"""
import glob
import json
import math
import numpy as np
import pandas as pd
import zoneinfo

NY = zoneinfo.ZoneInfo("America/New_York")
IST = zoneinfo.ZoneInfo("Asia/Kolkata")
OUT = "/home/user/PostHog/research/results"
TARGET = 3.0
# per-symbol session constants (minutes-of-day in the file's NY wall clock)
SESSIONS = {
    "NAS100": dict(orb=570, lo=571, hi=599, exit=960),   # true NY-time parquet
    "CRYPTO": dict(orb=990, lo=991, hi=1019, exit=1380), # tz-converted NY time
}

def run_days(days_by_date, spread_fn, buffer, commission, sess):
    trades = []
    ORB_MIN = sess["orb"]; ENTRY_HI = sess["hi"]; EXIT_MIN = sess["exit"]
    for d, day in days_by_date.items():
        s = spread_fn(d, day)
        rb = day[(day["mod"] >= sess["orb"]) & (day["mod"] <= sess["orb"] + 2)].head(1)
        if rb.empty:
            continue
        rb = rb.iloc[0]
        rh, rl = float(rb.high), float(rb.low)
        R0 = rh - rl
        if R0 <= 0 or R0 < 10 * s:
            continue
        cand = day[(day["mod"] > int(rb["mod"])) & (day["mod"] <= sess["hi"])]
        if cand.empty:
            continue
        bi = None
        for i, b in cand.iterrows():
            up = b.high >= rh; dn = b.low <= rl
            if up and dn:
                bi = None
                break
            if up:
                bi, bi_mod, direction, level = i, int(b["mod"]), 1, rh
                break
            if dn:
                bi, bi_mod, direction, level = i, int(b["mod"]), -1, rl
                break
        if bi is None:
            continue
        # close-confirm (from crossing candle onward, within window, cancel on opposite break)
        ci = None
        after = day[(day["mod"] >= bi_mod) & (day["mod"] <= sess["hi"])]
        for j, b in after.iterrows():
            if j != bi:
                if (direction == 1 and b.low <= rl) or (direction == -1 and b.high >= rh):
                    break
            if (direction == 1 and b.close >= rh) or (direction == -1 and b.close <= rl):
                ci = j
                break
        if ci is None:
            continue
        cb = day.loc[ci]
        if direction == 1:
            order = float(cb["high"]) + buffer
            stop = float(cb["low"]) - buffer
        else:
            order = float(cb["low"]) - buffer
            stop = float(cb["high"]) + buffer
        R = abs(order - stop)
        if R <= 0.3 * R0:
            continue
        # order lifetime 30 min from confirm candle
        life = day[(day["mod"] > int(cb["mod"])) & (day["mod"] <= min(int(cb["mod"]) + 30, sess["hi"]))]
        filled = False
        entry = None
        for j, b in life.iterrows():
            if (direction == 1 and b.low <= rl) or (direction == -1 and b.high >= rh):
                break
            if direction == 1 and b.high >= order:
                entry = order if b.open <= order else float(b.open)
                filled = True; fill_min = int(b["mod"])
                break
            if direction == -1 and b.low <= order:
                entry = order if b.open >= order else float(b.open)
                filled = True; fill_min = int(b["mod"])
                break
        if not filled:
            continue
        # manage to 16:00
        manage = day[(day["mod"] > fill_min) & (day["mod"] <= EXIT_MIN)]
        pnl = None
        for j, b in manage.iterrows():
            if direction == 1:
                if b.low <= stop:
                    pnl, reason = -R, "stop"; break
                if b.high >= entry + TARGET * R:
                    pnl, reason = TARGET * R, "target"; break
            else:
                if b.high >= stop:
                    pnl, reason = -R, "stop"; break
                if b.low <= entry - TARGET * R:
                    pnl, reason = TARGET * R, "target"; break
        if pnl is None:
            last = manage.iloc[-1] if len(manage) else day[day["mod"] <= EXIT_MIN].iloc[-1]
            pnl = (float(last.close) - entry) * (1 if direction == 1 else -1)
            reason = "time"
        net = (pnl - s - commission) / R
        trades.append(dict(date=str(d), dir=direction, R=R, pnlR=pnl / R, netR=net,
                           net_usd=pnl - s - commission, reason=reason,
                           entry_min=fill_min, spread=s))
    return pd.DataFrame(trades)

def analyze(name, t, year_col="year"):
    if t.empty:
        return dict(trades=0)
    yr = pd.to_datetime(t.date).dt.year
    res = dict(
        trades=len(t),
        win_rate=round(100 * (t.pnlR > 0).mean(), 1),
        total_netR=round(t.netR.sum(), 1),
        avg_netR=round(t.netR.mean(), 3),
        pf=round(t.loc[t.net_usd > 0, "net_usd"].sum() / abs(t.loc[t.net_usd < 0, "net_usd"].sum()), 2),
        avg_R_usd=round(t.R.mean(), 2),
        cost_in_R=round(t.spread.mean() / t.R.mean(), 3),
        reasons=t.reason.value_counts().to_dict(),
        per_year={int(y): dict(n=int((yr == y).sum()), wr=round(100 * (t[yr == y].pnlR > 0).mean(), 1),
                               netR=round(t[yr == y].netR.sum(), 1))
                  for y in sorted(yr.unique())},
    )
    return res

def coinflip(name, t, days_by_date, runs=30, sess=None):
    if t.empty:
        return {}
    rng = np.random.default_rng(5)
    tots, wrs = [], []
    for _ in range(runs):
        tot = 0.0; w = 0
        for _, x in t.iterrows():
            d = pd.Timestamp(x.date).date(); day = days_by_date[d]
            direction = rng.integers(0, 2) * 2 - 1
            R = x.R
            # use the real entry price region: entry = stop + dir*R; we don't store it; approximate with x.pnlR geometry:
            # store enough: recompute from R and reason is not possible; use day range midpoint as entry proxy
            if sess is not None:
                ob = day[day["mod"] == sess["orb"]]
            else:
                ob = day[day["mod"] == 990]
            mid = float(ob.iloc[0].close) if not ob.empty else float(day.iloc[0].close)
            stop = mid - direction * R
            tp = mid + direction * TARGET * R
            pnl = None
            EXIT_MIN = sess["exit"] if sess else 1380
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
                pnl = (float(last.close) - mid) * (1 if direction == 1 else -1)
            net = (pnl - x.spread - x.spread) / R  # commission approximated by spread level (conservative)
            tot += net
            w += pnl > 0
        tots.append(tot); wrs.append(100 * w / len(t))
    return dict(avg_wr=round(float(np.mean(wrs)), 1), avg_totR=round(float(np.mean(tots)), 1),
                p10=round(float(np.percentile(tots, 10)), 1), p90=round(float(np.percentile(tots, 90)), 1))

results = {}

# ---------------- NAS100 ----------------
files = sorted(glob.glob("/tmp/goldbt/nas100/nas100_m1_*.parquet"))
nas = pd.concat([pd.read_parquet(f) for f in files])
nas.index = pd.to_datetime(nas.index)
nas["mod"] = nas.index.hour * 60 + nas.index.minute
nas["date"] = nas.index.date
nas = nas[nas.index.dayofweek < 5]
SPREAD_NAS = {2025: 1.15, 2026: 0.96}
def nas_spread(d, day):
    return SPREAD_NAS[d.year]
nas_days = {d: g.sort_values("mod") for d, g in nas.groupby("date")}
t_nas = run_days(nas_days, nas_spread, buffer=1.0, commission=0.0, sess=SESSIONS["NAS100"])
t_nas.to_csv(f"{OUT}/nas100_confirmcont_trades.csv", index=False)
results["NAS100_spread_only"] = analyze("NAS100", t_nas)
results["NAS100_spread_only"]["coinflip"] = coinflip("NAS100", t_nas, nas_days, sess=SESSIONS["NAS100"])
# commission sensitivity ($6 RT per lot -> divide by R in points)
t_nc = t_nas.copy(); t_nc["net_usd"] = t_nc["net_usd"] - 6.0; t_nc["netR"] = t_nc["net_usd"] / t_nc["R"]
results["NAS100_comm6"] = analyze("NAS100c", t_nc)

# ---------------- crypto ----------------
def load_crypto(paths, frac_spread, name):
    frames = []
    for p in paths:
        df = pd.read_csv(p, header=None,
                         names=["ts", "open", "close", "high", "low", "vol"])
        df["dt"] = pd.to_datetime(df.ts, unit="ms", utc=True).dt.tz_convert(NY)
        frames.append(df)
    df = pd.concat(frames).sort_values("dt").drop_duplicates("dt")
    df["mod"] = df.dt.dt.hour * 60 + df.dt.dt.minute
    df["date"] = df.dt.dt.date
    df = df[df.dt.dt.dayofweek < 5]
    days = {d: g.sort_values("mod") for d, g in df.groupby("date")}
    def spread_fn(d, day):
        rb = day[(day["mod"] >= SESSIONS["CRYPTO"]["orb"]) & (day["mod"] <= SESSIONS["CRYPTO"]["orb"] + 2)]
        px = float(rb.iloc[0].close) if not rb.empty else float(day.iloc[0].close)
        return frac_spread * px
    t = run_days(days, spread_fn, buffer=1.0, commission=6.0, sess=SESSIONS["CRYPTO"])
    return t, days

for coin, paths in [("BTC", ["/tmp/goldbt/btc_2017.csv", "/tmp/goldbt/btc_2018.csv", "/tmp/goldbt/btc_2019.csv"]),
                    ("ETH", ["/tmp/goldbt/eth_2017.csv", "/tmp/goldbt/eth_2018.csv", "/tmp/goldbt/eth_2019.csv"])]:
    for frac, tag in [(0.0002, "exchange2bps"), (0.0015, "cfd15bps")]:
        t, days = load_crypto(paths, frac, coin)
        t.to_csv(f"{OUT}/{coin.lower()}_confirmcont_{tag}_trades.csv", index=False)
        r = analyze(coin, t)
        r["coinflip"] = coinflip(coin, t, days, runs=20, sess=SESSIONS["CRYPTO"])
        results[f"{coin}_{tag}"] = r

print(json.dumps(results, indent=2))
json.dump(results, open(f"{OUT}/cross_asset_summary.json", "w"), indent=2)
