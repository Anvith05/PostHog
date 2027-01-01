#!/usr/bin/env python3
"""
Swing backtests on daily XAU/USD 2004-06 -> 2026-05 (Kaggle MT5 daily to 2024-12-31,
spliced with daily OHLCV derived from FTMO M1 2025-01-02 -> 2026-05-15).

A) Monthly momentum: hold gold next month if trailing 12m return > 0, else cash.
   Lookbacks 3/6/12m. Costs on switch: $0.51/oz spread+commission; swap 7.5%/yr on notional
   while long (FTMO 2026 calibration -95 pts/lot/night ~ -0.95/oz ~ 7.6%/yr at $4,560).
B) Pullback swing: daily EMA50>EMA200 & close>EMA50; pullback to EMA21; then within 5 days
   enter when price exceeds the previous day's high (buy-stop, fill at max(trigger, open));
   stop = lowest setup low - 0.4*ATR14; target 2R (variants: 3R, exit close<EMA50).
   1% risk compounding, 1 oz min lot, margin 1:15 cap, swap nightly, costs $0.51/oz round trip.
All fills on mid prices; costs deducted per trade; conservative intrabar (stop first).
"""
import json
import math
import numpy as np
import pandas as pd

DAILY_KAGGLE = "/tmp/goldbt/XAU_1d.csv"
M1_FTMO = "/tmp/goldbt/XAUUSD_m1_ftmo.csv"
OUT = "/home/user/PostHog/research/results"

SPREAD_OZ = 0.45
COMM_OZ = 0.06
COST_RT = SPREAD_OZ + COMM_OZ
SWAP_RATE = 0.075
RISK_PCT = 0.01
LEVERAGE = 15
MIN_OZ = 1.0
STEP_OZ = 1.0


def load_daily():
    k = pd.read_csv(DAILY_KAGGLE, sep=";")
    k["date"] = pd.to_datetime(k["Date"], format="%Y.%m.%d %H:%M")
    k = k[["date", "Open", "High", "Low", "Close"]].rename(
        columns={"Open": "open", "High": "high", "Low": "low", "Close": "close"})
    k = k.sort_values("date").reset_index(drop=True)
    k = k[k.date < "2025-01-01"]

    m1 = pd.read_csv(M1_FTMO, parse_dates=["datetime"]).sort_values("datetime")
    m1["date"] = m1.datetime.dt.date
    d = m1.groupby("date").agg(open=("open", "first"), high=("high", "max"),
                               low=("low", "min"), close=("close", "last")).reset_index()
    d["date"] = pd.to_datetime(d.date)
    d = d[d.date >= "2025-01-01"]
    df = pd.concat([k, d]).sort_values("date").drop_duplicates(subset="date", keep="last").reset_index(drop=True)
    df.to_csv(f"{OUT}/xau_daily_2004_2026.csv", index=False)
    return df


def perf(curve, label):
    c = curve.sort_values("date").set_index("date")["equity"]
    c.index = pd.to_datetime(c.index)
    ret = c.pct_change().dropna()
    yrs = max((c.index[-1] - c.index[0]).days / 365.25, 1e-9)
    total = c.iloc[-1] / c.iloc[0] - 1
    dd = float((c / c.cummax() - 1).min())
    sharpe = float(ret.mean() / ret.std() * math.sqrt(252)) if ret.std() > 0 else None
    return dict(label=label, final=round(float(c.iloc[-1]), 0), total_pct=round(100 * total, 1),
                cagr_pct=round(100 * ((1 + total) ** (1 / yrs) - 1), 2),
                max_dd_pct=round(100 * dd, 1), sharpe=round(sharpe, 2) if sharpe else None,
                years=round(yrs, 2))



# Annualized financing on notional while long: Fed funds avg + ~3.0% retail markup, floor 3%.
# Calibrated to FTMO 2026 observed swap (-95 pts/lot/night ~ 7.6%/yr at $4,560).
SWAP_SCHED = {2004: 4.5, 2005: 6.2, 2006: 8.0, 2007: 8.0, 2008: 4.9, 2009: 3.2, 2010: 3.2,
              2011: 3.1, 2012: 3.1, 2013: 3.1, 2014: 3.1, 2015: 3.1, 2016: 3.4, 2017: 4.0,
              2018: 4.8, 2019: 5.4, 2020: 3.7, 2021: 3.1, 2022: 4.7, 2023: 8.0, 2024: 8.3,
              2025: 7.5, 2026: 7.0}

SWAP_SCALE = 1.0

def swap_rate_for(dates):
    return pd.Series([SWAP_SCHED.get(d.year, 7.0) for d in dates], index=dates) * SWAP_SCALE / 100.0

# ---------------- A) monthly momentum ----------------
def momentum(df, lookback_months=12, swap=SWAP_RATE):
    df = df.copy().reset_index(drop=True)
    df["month"] = df.date.dt.to_period("M")
    me = df.groupby("month").tail(1).reset_index(drop=True)
    me["sig"] = me.close / me.close.shift(lookback_months) - 1.0   # months, on month-end rows
    # signal available at END of month m applies to month m+1 (no lookahead)
    sig_by_month = {}
    for j in range(len(me)):
        if j == 0 or pd.isna(me.sig[j-1]):
            continue
        sig_by_month[me.month[j]] = me.sig[j-1]
    rates = swap_rate_for(df.date)
    pos, eq = 0, 10000.0
    rows = []
    switches = swap_paid = costs_paid = 0
    for i in range(1, len(df)):
        prev_close, close = df.close[i-1], df.close[i]
        s = sig_by_month.get(df.month[i])
        desired = 1 if (s is not None and s > 0) else 0
        day_ret = 0.0
        if pos == 1 and desired == 1:
            day_ret = close / prev_close - 1 - rates.iloc[i] / 365
            swap_paid += rates.iloc[i] / 365 * close
        elif pos == 1 and desired == 0:
            day_ret = close / prev_close - 1 - COST_RT / close
            costs_paid += COST_RT
            switches += 1
            pos = 0
        elif pos == 0 and desired == 1:
            pos = 1
            day_ret = -COST_RT / close
            costs_paid += COST_RT
            switches += 1
        eq *= (1 + day_ret)
        rows.append(dict(date=df.date[i], equity=eq, pos=pos))
    curve = pd.DataFrame(rows)
    return curve, dict(switches=switches, costs_paid=round(costs_paid, 0),
                       swap_paid=round(swap_paid, 0),
                       exposure_pct=round(100 * curve.pos.mean(), 1))


# ---------------- B) pullback swing ----------------
def pullback(df, target_mult=2.0, use_ema_exit=False, swap=SWAP_RATE):
    df = df.copy().reset_index(drop=True)
    df["ema21"] = df.close.ewm(span=21, adjust=False).mean()
    df["ema50"] = df.close.ewm(span=50, adjust=False).mean()
    df["ema200"] = df.close.ewm(span=200, adjust=False).mean()
    tr = pd.concat([df.high - df.low,
                    (df.high - df.close.shift()).abs(),
                    (df.low - df.close.shift()).abs()], axis=1).max(axis=1)
    df["atr14"] = tr.ewm(span=14, adjust=False).mean()
    rates = swap_rate_for(df.date)

    eq, pos, pending = 10000.0, None, None
    trades, rows = [], []
    for i in range(210, len(df)):
        r = df.iloc[i]
        prev = df.iloc[i-1]
        if pos is not None:
            exit_price, reason = None, None
            if r.low <= pos["stop"]:
                exit_price, reason = pos["stop"], "stop"
            elif r.high >= pos["tp"]:
                exit_price, reason = pos["tp"], "target"
            elif use_ema_exit and r.close < r.ema50:
                exit_price, reason = r.close, "ema50"
            if exit_price is not None:
                mid_pnl = exit_price - pos["entry"]
                held_nights = max((r.date - pos["entry_date"]).days, 1)
                swap_cost = pos["price_avg"] * pos["swap_rate"] / 365 * held_nights
                net_pnl = mid_pnl - COST_RT - swap_cost
                pnl_usd = net_pnl * pos["oz"]
                eq += pnl_usd
                trades.append(dict(date=str(r.date.date()), entry_date=str(pos["entry_date"].date()),
                                   entry=round(pos["entry"], 2), stop=round(pos["stop"], 2),
                                   R=round(pos["R"], 2), net_R=round(net_pnl / pos["R"], 3),
                                   mid_R=round(mid_pnl / pos["R"], 3), pnl_usd=round(pnl_usd, 2),
                                   oz=pos["oz"], reason=reason, held_nights=held_nights,
                                   breach=int(pos["breach"])))
                pos = None
            else:
                pos["price_avg"] = (pos["price_avg"] + r.close) / 2
        else:
            trend_up = r.ema50 > r.ema200 and r.close > r.ema50
            if pending is None:
                if trend_up and r.low <= r.ema21:
                    pending = dict(days_left=5, setup_low=r.low)
            else:
                if not trend_up:
                    pending = None
                else:
                    pending["setup_low"] = min(pending["setup_low"], r.low)
                    trig = prev.high                     # previous day's high
                    if r.high >= trig:
                        entry = max(trig, r.open)
                        stop = pending["setup_low"] - 0.4 * r.atr14
                        R = entry - stop
                        if R > 0:
                            risk_amt = eq * RISK_PCT
                            oz = math.floor(risk_amt / R / STEP_OZ) * STEP_OZ
                            oz = min(oz, math.floor(LEVERAGE * eq * 0.9 / r.close / STEP_OZ) * STEP_OZ)
                            breach = oz * R / eq > RISK_PCT * 1.001
                            if oz < MIN_OZ:
                                oz, breach = MIN_OZ, True
                            pos = dict(entry=entry, stop=stop, tp=entry + target_mult * R,
                                       R=R, oz=oz, entry_date=r.date, price_avg=r.close,
                                       breach=breach, swap_rate=rates.iloc[i])
                        pending = None
                    else:
                        pending["days_left"] -= 1
                        if pending["days_left"] <= 0:
                            pending = None
        rows.append(dict(date=r.date, equity=eq, pos=int(pos is not None)))
    return pd.DataFrame(trades), pd.DataFrame(rows)


def main():
    df = load_daily()
    print("daily rows", len(df), df.date.min(), "->", df.date.max())
    results = {}

    c = df.set_index("date")[["close"]].rename(columns={"close": "equity"})
    c["equity"] = 10000 * c["equity"] / c["equity"].iloc[0]
    results["buy_hold"] = perf(c.reset_index(), "buy_hold")

    for lb, name in [(3, "mom3m"), (6, "mom6m"), (12, "mom12m")]:
        curve, extra = momentum(df, lookback_months=lb)
        st = perf(curve, name)
        st.update(extra)
        results[name] = st
        curve.to_csv(f"{OUT}/swing_curve_{name}.csv", index=False)
    global SWAP_SCALE
    for scale, nm in [(0.5, "mom12m_swapx05"), (1.5, "mom12m_swapx15")]:
        SWAP_SCALE = scale
        curve, extra = momentum(df, lookback_months=12)
        st = perf(curve, nm)
        st.update(extra)
        results[nm] = st
    SWAP_SCALE = 1.0

    for tm, ex, nm in [(2.0, False, "pull2R"), (3.0, False, "pull3R"), (2.0, True, "pull2R_emaexit")]:
        tdf, curve = pullback(df, target_mult=tm, use_ema_exit=ex)
        st = perf(curve, nm)
        st["exposure_pct"] = round(100 * curve.pos.mean(), 1)
        if len(tdf):
            st.update(dict(
                trades=len(tdf),
                win_rate=round(100 * (tdf.net_R > 0).mean(), 1),
                avg_net_R=round(tdf.net_R.mean(), 3),
                avg_mid_R=round(tdf.mid_R.mean(), 3),
                total_net_R=round(tdf.net_R.sum(), 1),
                pf=round(tdf.loc[tdf.pnl_usd > 0, "pnl_usd"].sum() / abs(tdf.loc[tdf.pnl_usd < 0, "pnl_usd"].sum()), 2),
                median_hold_nights=int(tdf.held_nights.median()),
                minlot_breach_n=int(tdf.breach.sum()),
            ))
            tdf.to_csv(f"{OUT}/swing_trades_{nm}.csv", index=False)
            t = tdf.copy()
            t["year"] = pd.to_datetime(t.date).dt.year
            yr = t.groupby("year").net_R.agg(["sum", "count"]).round(2)
            st["yearly_net_R"] = {int(k): [float(v["sum"]), int(v["count"])] for k, v in yr.iterrows()}
            for lab, a, b in [("2005-14", 2005, 2014), ("2015-23", 2015, 2023), ("2024-26", 2024, 2026)]:
                seg = t[(t.year >= a) & (t.year <= b)]
                st[f"netR_{lab}"] = round(float(seg.net_R.sum()), 1)
        curve.to_csv(f"{OUT}/swing_curve_{nm}.csv", index=False)
        results[nm] = st

    with open(f"{OUT}/swing_summary.json", "w") as f:
        json.dump(results, f, indent=2, default=str)
    print(json.dumps(results, indent=2, default=str))


if __name__ == "__main__":
    main()
