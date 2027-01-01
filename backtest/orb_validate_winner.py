#!/usr/bin/env python3
"""Validate the two WR>=40% variants: trade logs, equity curves, coin-flip baseline, streaks."""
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
EXIT_MIN = 1380

bars = pd.read_csv(M1, parse_dates=["datetime"]).sort_values("datetime").reset_index(drop=True)
bars["date"] = bars.datetime.dt.date
bars["mod"] = bars.datetime.dt.hour * 60 + bars.datetime.dt.minute
ny = (bars.datetime - pd.Timedelta(hours=7)).dt.tz_localize(zoneinfo.ZoneInfo("America/New_York"))
bars["uh"] = ny.dt.tz_convert("UTC").dt.hour
sp = pd.read_csv(SP); sp = sp[sp.symbol == "XAUUSD"]
tbl = dict(zip(sp.hour_utc, sp.p50 / 100.0))
bars["spread"] = bars.uh.map(tbl).fillna(0.45)
d1 = bars.groupby("date").agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"))
tr_ = pd.concat([d1.high - d1.low, (d1.high - d1.close.shift()).abs(), (d1.low - d1.close.shift()).abs()], axis=1).max(axis=1)
d1["atr20"] = tr_.rolling(20).mean()
days = {d: g.sort_values("mod") for d, g in bars.groupby("date")}

def find_trade(day, confirm="close_strict"):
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
    cand = np.where((M > ORB) & (M <= 1019))[0]
    if not len(cand):
        return None
    bi = None
    for i in cand:
        up = H[i] >= rh; dn = L[i] <= rl
        if up and dn:
            return None          # both-break -> skip day
        if up:
            bi, direction, level = i, 1, rh
            break
        if dn:
            bi, direction, level = i, -1, rl
            break
    if bi is None:
        return None
    tol = 0.2 * R0
    ok = (direction == 1 and C[bi] >= rh + tol) or (direction == -1 and C[bi] <= rl - tol)
    if not ok:
        for j in range(bi + 1, len(cand)):
            i2 = cand[j]
            if (direction == 1 and L[i2] <= rl) or (direction == -1 and H[i2] >= rh):
                return None
            if (direction == 1 and C[i2] >= rh + tol) or (direction == -1 and C[i2] <= rl - tol):
                bi = i2
                break
        else:
            return None
    entry = C[bi]
    stop = rl if direction == 1 else rh
    R = abs(entry - stop)
    if R <= 0:
        return None
    pnl, reason = None, None
    for j in range(bi + 1, len(M)):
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
        last = day[day["mod"] <= EXIT_MIN].iloc[-1]
        pnl = (float(last.close) - entry) * (1 if direction == 1 else -1)
        reason = "time"
    return dict(date=str(day.date.iloc[0]), dir=direction, entry=round(float(entry), 2),
                stop=round(float(stop), 2), R=round(R, 2), pnlR=pnl / R,
                netR=(pnl - s - COMM) / R, net_usd=pnl - s - COMM, reason=reason,
                entry_min=int(M[bi]), spread=s)

def curve_from(tdf, risk=0.005):
    eq, rows = 10000.0, []
    for _, t in tdf.iterrows():
        oz = (eq * risk) / t.R
        eq += t.net_usd * oz
        rows.append(dict(date=t.date, equity=eq))
    return pd.DataFrame(rows)

def metrics(curve, tdf):
    c = curve.set_index("date").equity
    c.index = pd.to_datetime(c.index)
    ret = c.pct_change().dropna()
    yrs = (c.index[-1] - c.index[0]).days / 365.25
    dd = float((c / c.cummax() - 1).min())
    return dict(final=round(float(c.iloc[-1]), 0), total_pct=round(100 * (c.iloc[-1] / 10000 - 1), 1),
                cagr_pct=round(100 * ((c.iloc[-1] / 10000) ** (1 / max(yrs, 1e-9)) - 1), 2),
                max_dd_pct=round(100 * dd, 1),
                sharpe=round(float(ret.mean() / ret.std() * math.sqrt(252)), 2) if ret.std() > 0 else None)

trades = [find_trade(g) for d, g in days.items()]
t = pd.DataFrame([x for x in trades if x is not None]).reset_index(drop=True)
t.to_csv(f"{OUT}/orb_winner_closestrict_trades.csv", index=False)

# coin-flip baseline: same entries, same R, flipped random direction
def coin_flip_day(day, real):
    rb = day[day["mod"] == ORB].iloc[0]
    rh, rl = float(rb.high), float(rb.low)
    d = pd.Timestamp(real["date"]).date()
    day_ = days[d]
    entry_min = real["entry_min"]; R = real["R"]; entry = real["entry"]
    direction = 1 if np.random.default_rng(abs(hash(real["date"])) % (2**32)).random() < 0.5 else -1
    if direction == 1:
        stop, tp = entry - R, entry + 3 * R
    else:
        stop, tp = entry + R, entry - 3 * R
    after = day_[day_["mod"] > entry_min]
    for _, b in after.iterrows():
        if b["mod"] > EXIT_MIN:
            break
        if direction == 1:
            if b.low <= stop:
                return -R
            if b.high >= tp:
                return 3 * R
        else:
            if b.high >= stop:
                return -R
            if b.low <= tp:
                return 3 * R
    last = day_[day_["mod"] <= EXIT_MIN].iloc[-1]
    return (float(last.close) - entry) * (1 if direction == 1 else -1)

rng = np.random.default_rng(7)
runs = []
for run in range(30):
    tot = 0.0
    wr_n = wr_w = 0
    for _, x in t.iterrows():
        d = pd.Timestamp(x.date).date()
        day = days[d]
        rb = day[day["mod"] == ORB].iloc[0]
        s = float(rb.spread)
        direction = rng.integers(0, 2) * 2 - 1
        R = x.R; entry = x.entry
        stop = entry - direction * R
        tp = entry + direction * 3 * R
        pnl = None
        after = day[day["mod"] > x.entry_min]
        for _, b in after.iterrows():
            if b["mod"] > EXIT_MIN:
                break
            if direction == 1:
                if b.low <= stop:
                    pnl, reason2 = -R, "stop"; break
                if b.high >= tp:
                    pnl, reason2 = 3 * R, "target"; break
            else:
                if b.high >= stop:
                    pnl, reason2 = -R, "stop"; break
                if b.low <= tp:
                    pnl, reason2 = 3 * R, "target"; break
        if pnl is None:
            last = day[day["mod"] <= EXIT_MIN].iloc[-1]
            pnl = (float(last.close) - entry) * (1 if direction == 1 else -1)
        tot += (pnl - s - COMM) / R
        if pnl > 0:
            wr_w += 1
        wr_n += 1
    runs.append(dict(totR=tot, wr=100 * wr_w / wr_n))
cf = pd.DataFrame(runs)

curve = curve_from(t)
m = metrics(curve, t)
t["year"] = pd.to_datetime(t.date).dt.year
wr_is = round(100 * (t[t.year == 2025].pnlR > 0).mean(), 1)
wr_oos = round(100 * (t[t.year == 2026].pnlR > 0).mean(), 1)
t["ym"] = pd.to_datetime(t.date).dt.strftime("%Y-%m")
monthly = t.groupby("ym").netR.agg(["sum", "count"]).round(2)
s = (t.netR > 0).astype(int)
mx = c2 = 0
for v in (1 - s):
    c2 = c2 + 1 if v else 0
    mx = max(mx, c2)
summary = dict(
    variant="close_strict + skip both-break days, target 3R, range>=10x spread",
    trades=len(t), win_rate=round(100 * (t.pnlR > 0).mean(), 1), wr_2025=wr_is, wr_2026=wr_oos,
    n_2025=int((t.year == 2025).sum()), n_2026=int((t.year == 2026).sum()),
    total_netR=round(t.netR.sum(), 1), avg_netR=round(t.netR.mean(), 3),
    pf=round(t.loc[t.net_usd > 0, "net_usd"].sum() / abs(t.loc[t.net_usd < 0, "net_usd"].sum()), 2),
    reasons=t.reason.value_counts().to_dict(),
    longest_losing_streak=int(mx),
    equity=m, coin_flip_30runs=dict(avg_WR=round(cf.wr.mean(), 1), avg_totR=round(cf.totR.mean(), 1),
                                    p90_totR=round(cf.totR.quantile(.9), 1), p10_totR=round(cf.totR.quantile(.1), 1)),
    monthly=monthly.to_dict("index"),
    dirs=t.groupby("dir").netR.agg(["mean", "count"]).round(3).to_dict("index"),
)
print(json.dumps(summary, indent=2, default=str))
json.dump(summary, open(f"{OUT}/orb_winner_validation.json", "w"), indent=2, default=str)
curve.to_csv(f"{OUT}/orb_winner_curve.csv", index=False)
