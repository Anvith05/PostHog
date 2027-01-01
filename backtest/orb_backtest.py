#!/usr/bin/env python3
"""
ORB backtest on real FTMO MT5 1-minute XAU/USD data (2025-01-02 -> 2026-05-15).

Strategy (from FxBacktest gold audit):
  - Range = the 09:30 New York 1-minute candle (file minute 990; file time = NY+7).
  - First candle 09:31-09:59 NY that trades through the high -> BUY; through the low -> SELL.
  - Stop = opposite end of range; Target = 2R (also 1R/3R variants); flat by 16:00 NY.
  - One trade/day; candle breaking both sides -> -1R loss; stop wins ties.

Cost model (TradeifyFX, per oz):
  - Spread once per round trip (hour-specific measured p50 from FTMO live capture,
    or fixed sensitivity values), plus commission $3/lot/side = $0.06/oz round trip.
  - Fill model: triggers/fills on mid prices as in the original audit, then deduct
    spread + commission per trade (matches "every trade pays the spread once").
    Optional stop slippage sensitivity.

Baselines: coin-flip direction (same entries), random-minute range, buy & hold.
"""
import json
import math
import numpy as np
import pandas as pd

M1_PATH = "/tmp/goldbt/XAUUSD_m1_ftmo.csv"
SPREADS_PATH = "/tmp/goldbt/spreads_summary.csv"
OUT_PREFIX = "/home/user/PostHog/research/results/orb"

COMMISSION_OZ = 0.06          # $3/lot/side, 100 oz/lot -> $0.06/oz round turn
RISK_PCT = 0.005              # 0.5% risk per trade
MIN_OZ = 1.0                  # volume_min 0.01 lot = 1 oz
STEP_OZ = 1.0                 # volume_step 0.01 lot = 1 oz
LEVERAGE = 15                 # evaluation accounts 1:15
STOP_SLIPPAGE = 0.0           # $/oz extra when stopped out (sensitivity)

ORB_BAR = 990                 # 09:30 NY in file time (NY+7)
ENTRY_LO, ENTRY_HI = 991, 1019  # 09:31..09:59 NY
EXIT_MIN = 1380               # 16:00 NY
RAND_LO, RAND_HI = 600, 1290  # random-range window 03:00..14:30 NY (NY+7 -> 10:00..21:30? see note)
# NOTE: 03:00 NY = 10:00 file; 14:30 NY = 21:30 file. We draw ranges from file minutes 600..1290.

def load_bars():
    df = pd.read_csv(M1_PATH, parse_dates=["datetime"]).sort_values("datetime").reset_index(drop=True)
    df["date"] = df.datetime.dt.date
    df["mod"] = df.datetime.dt.hour * 60 + df.datetime.dt.minute
    # NY wall time = file time - 7h (file tz = NY+7, US-DST aligned)
    ny_naive = df.datetime - pd.Timedelta(hours=7)
    ny = ny_naive.dt.tz_localize("America/New_York")
    df["utc_hour"] = ny.dt.tz_convert("UTC").dt.hour
    return df

def load_spread_p50():
    sp = pd.read_csv(SPREADS_PATH)
    sp = sp[sp.symbol == "XAUUSD"]
    tbl = dict(zip(sp.hour_utc, sp.p50 / 100.0))  # points -> $/oz
    return tbl

def spread_for(df, tbl):
    return df.utc_hour.map(tbl).fillna(0.45)

def run_variant(bars, days, spread_tbl, target_mult=2.0, range_filter=0.0,
                fixed_spread=None, side_flip=None, random_range=None, rng=None):
    """Returns list of trade dicts. range_filter: min range as multiple of spread.
    side_flip: 'coin' flips direction; random_range: (bars_by_date) pick random minute."""
    trades = []
    for date, day in days.items():
        s_day = day.spread.iloc[0] if fixed_spread is None else fixed_spread
        # --- range candle ---
        if random_range is not None:
            cand = random_range.get(date)
            if cand is None or cand.empty:
                continue
            rbar = cand.iloc[0]
            rb_min = int(rbar["mod"])
        else:
            rb = day[day["mod"] == ORB_BAR]
            if rb.empty:
                continue
            rbar = rb.iloc[0]
            rb_min = ORB_BAR
        rh, rl = float(rbar["high"]), float(rbar["low"])
        R = rh - rl
        if R <= 0:
            continue
        if R < range_filter * s_day:
            continue
        # --- find first break candle after range candle ---
        after = day[(day["mod"] > rb_min) & (day["mod"] < EXIT_MIN)]
        entry = None
        for _, b in after.iterrows():
            up = b.high >= rh
            dn = b.low <= rl
            if up and dn:
                # both sides broken in one candle -> direction by candle colour, -1R
                direction = 1 if b.close >= b.open else -1
                entry = dict(kind="both", date=date, R=R, s=s_day, direction=direction,
                             entry_min=int(b["mod"]))
                break
            if up:
                entry = dict(kind="break", date=date, R=R, s=s_day, direction=1,
                             entry_min=int(b["mod"]))
                break
            if dn:
                entry = dict(kind="break", date=date, R=R, s=s_day, direction=-1,
                             entry_min=int(b["mod"]))
                break
        if entry is None:
            continue
        s = entry["s"]
        direction = entry["direction"]
        if side_flip == "coin":
            direction = 1 if rng.random() < 0.5 else -1
        if entry["kind"] == "both":
            mid_pnl = -R
            exit_reason = "bothbreak"
            slippage = 0.0
        else:
            if direction == 1:
                stop_level, tp_level = rl, rh + target_mult * R
            else:
                stop_level, tp_level = rh, rl - target_mult * R
            mid_pnl, exit_reason, slippage = None, None, 0.0
            for _, b in day[(day["mod"] >= entry["entry_min"]) & (day["mod"] <= EXIT_MIN)].iterrows():
                hit_stop = (direction == 1 and b.low <= stop_level) or (direction == -1 and b.high >= stop_level)
                hit_tp = (direction == 1 and b.high >= tp_level) or (direction == -1 and b.low <= tp_level)
                if hit_stop:  # stop first (conservative tie rule)
                    mid_pnl = -R
                    exit_reason = "stop"
                    slippage = STOP_SLIPPAGE
                    break
                if hit_tp:
                    mid_pnl = target_mult * R
                    exit_reason = "target"
                    break
            if mid_pnl is None:
                b = day[day["mod"] <= EXIT_MIN].iloc[-1]
                mid_pnl = (float(b.close) - stop_level) * 0  # placeholder
                if direction == 1:
                    mid_pnl = float(b.close) - rh
                else:
                    mid_pnl = rl - float(b.close)
                exit_reason = "time"
        net_pnl = mid_pnl - s - COMMISSION_OZ - slippage
        trades.append(dict(
            date=str(date), dir=direction, R=R, spread=s, mid_R=mid_pnl / R,
            net_R=net_pnl / R, mid_pnl=mid_pnl, net_pnl=net_pnl,
            reason=exit_reason, entry_min=entry["entry_min"],
        ))
    return pd.DataFrame(trades)

def size_and_curve(trades_df, bars_by_date):
    """0.5% risk sizing with 1 oz minimum, compounding equity; margin check 1:15."""
    eq = 10000.0
    rows = []
    max_margin_use = 0.0
    skipped_small = 0
    for _, t in trades_df.iterrows():
        price = bars_by_date[pd.Timestamp(t["date"]).date()].close.iloc[-1]  # approx day price
        risk_amt = eq * RISK_PCT
        oz_risk = math.floor(risk_amt / t["R"] / STEP_OZ) * STEP_OZ
        oz_margin = math.floor(LEVERAGE * eq * 0.9 / price / STEP_OZ) * STEP_OZ  # keep margin <=90% of equity
        oz = min(oz_risk, oz_margin)
        actual_risk_pct = None
        if oz < MIN_OZ:
            oz = MIN_OZ
            actual_risk_pct = (oz * t["R"]) / eq
        pnl = t["net_pnl"] * oz
        notional = oz * price
        margin = notional / LEVERAGE
        max_margin_use = max(max_margin_use, margin / eq)
        eq += pnl
        rows.append(dict(date=t["date"], oz=oz, pnl=pnl, eq=eq,
                         risk_pct=actual_risk_pct if actual_risk_pct else risk_amt / eq))
    if not rows:
        return pd.DataFrame(), 0.0, 0
    return pd.DataFrame(rows), max_margin_use, skipped_small

def stats(tdf, curve, all_dates=None):
    if tdf.empty:
        return {}
    wins = (tdf.net_R > 0).sum()
    losses = (tdf.net_R < 0).sum()
    pf = tdf.loc[tdf.net_pnl > 0, "net_pnl"].sum() / abs(tdf.loc[tdf.net_pnl < 0, "net_pnl"].sum()) if losses else float("inf")
    d = dict(
        trades=int(len(tdf)),
        win_rate=round(100 * wins / len(tdf), 1),
        avg_net_R=round(tdf.net_R.mean(), 4),
        avg_mid_R=round(tdf.mid_R.mean(), 4),
        total_net_R=round(tdf.net_R.sum(), 1),
        total_mid_R=round(tdf.mid_R.sum(), 1),
        profit_factor=round(pf, 2),
        stop_pct=round(100 * (tdf.reason == "stop").mean(), 1),
        target_pct=round(100 * (tdf.reason == "target").mean(), 1),
        time_pct=round(100 * (tdf.reason == "time").mean(), 1),
        bothbreak_n=int((tdf.reason == "bothbreak").sum()),
        avg_spread=round(tdf.spread.mean(), 3),
    )
    if not curve.empty:
        eq = curve.set_index("date")["eq"].sort_index()
        eq.index = pd.to_datetime(eq.index)
        if all_dates is not None and len(all_dates):
            idx = pd.to_datetime(pd.Series(sorted(all_dates)))
            eq = eq.reindex(idx).ffill().bfill()
        ret = eq.pct_change().dropna()
        yrs = max(len(eq) / 252.0, 1e-9)
        d["final_equity"] = round(float(curve.sort_values("date")["eq"].iloc[-1]), 0)
        d["cagr_pct"] = round(100 * ((eq.iloc[-1] / eq.iloc[0]) ** (1 / yrs) - 1), 2)
        dd = (eq / eq.cummax() - 1).min()
        d["max_dd_pct"] = round(100 * dd, 1)
        d["sharpe_daily"] = round(float(ret.mean() / ret.std() * math.sqrt(252)), 2) if ret.std() > 0 else None
        d["risk_breach_n"] = int((curve.risk_pct > 0.01).sum())
    return d

def main():
    bars = load_bars()
    spread_tbl = load_spread_p50()
    bars["spread"] = spread_for(bars, spread_tbl)
    days = {d: g.sort_values("mod") for d, g in bars.groupby("date")}
    print(f"bars={len(bars)} days={len(days)}")

    # buy & hold benchmark
    closes = bars.groupby("date").close.last()
    bh_ret = closes.pct_change().dropna()
    bh_total = float((1 + bh_ret).prod() - 1)
    bh_years = len(closes) / 252.0
    bh_cagr = (1 + bh_total) ** (1 / bh_years) - 1
    bh_dd = float(((closes / closes.cummax()) - 1).min())
    # daily gold closes for later use
    closes.to_frame("close").to_csv("/home/user/PostHog/research/results/ftmo_daily_closes_2025_2026.csv")

    results = {"window": [str(bars.date.min()), str(bars.date.max())],
               "buy_hold": dict(total_pct=round(100 * bh_total, 1), cagr_pct=round(100 * bh_cagr, 2),
                                max_dd_pct=round(100 * bh_dd, 1))}

    variants = [
        ("2R_nofilter", 2.0, 0.0, None),
        ("2R_f10", 2.0, 10.0, None),
        ("2R_f20", 2.0, 20.0, None),
        ("3R_nofilter", 3.0, 0.0, None),
        ("3R_f10", 3.0, 10.0, None),
        ("1R_nofilter", 1.0, 0.0, None),
        ("1R_f10", 1.0, 10.0, None),
    ]
    for name, tgt, flt, _ in variants:
        t = run_variant(bars, days, spread_tbl, target_mult=tgt, range_filter=flt)
        curve, mmax, _ = size_and_curve(t, days)
        st = stats(t, curve, all_dates=closes.index)
        st["max_margin_use"] = round(mmax * 100, 1)
        results[name] = st
        t.to_csv(f"{OUT_PREFIX}_trades_{name}.csv", index=False)
        if not curve.empty:
            curve.to_csv(f"{OUT_PREFIX}_curve_{name}.csv", index=False)

    # fixed spread sensitivity on 2R_f10
    for fs in (0.30, 0.45, 0.60, 0.80):
        t = run_variant(bars, days, spread_tbl, target_mult=2.0, range_filter=10.0, fixed_spread=fs)
        st = stats(t, pd.DataFrame())
        results[f"2R_f10_spread_{fs}"] = {k: st.get(k) for k in
                                          ("trades", "win_rate", "avg_net_R", "total_net_R", "profit_factor")}

    # coin-flip baseline on same entries (2R, f10): 100 runs
    flip_totals = []
    for seed in range(100):
        rng = np.random.default_rng(seed)
        t = run_variant(bars, days, spread_tbl, target_mult=2.0, range_filter=10.0, side_flip="coin", rng=rng)
        flip_totals.append(t.net_R.sum())
    results["coinflip_2R_f10"] = dict(runs=100, avg_total_net_R=round(float(np.mean(flip_totals)), 1),
                                      p90=round(float(np.percentile(flip_totals, 90)), 1),
                                      p10=round(float(np.percentile(flip_totals, 10)), 1))

    # random-minute range baseline (2R): 30 runs, gross-window same as audit, net with costs
    rand, rand_f10 = {}, {}
    for seed in range(30):
        rng = np.random.default_rng(1000 + seed)
        pick = {}
        for d, g in days.items():
            cand = g[(g["mod"] >= RAND_LO) & (g["mod"] <= RAND_HI)]
            if cand.empty:
                continue
            m = int(rng.choice(cand["mod"].values))
            pick[d] = g[g["mod"] == m].head(1)
        t = run_variant(bars, days, spread_tbl, target_mult=2.0, range_filter=0.0, random_range=pick, rng=rng)
        rand.setdefault("totals", []).append(float(t.net_R.sum()))
        rand.setdefault("mid", []).append(float(t.mid_R.sum()))
        t10 = run_variant(bars, days, spread_tbl, target_mult=2.0, range_filter=10.0, random_range=pick, rng=rng)
        rand_f10.setdefault("totals", []).append(float(t10.net_R.sum()))
    results["randomminute_2R_nofilter"] = dict(runs=30, avg_total_net_R=round(float(np.mean(rand["totals"])), 1),
                                               p90=round(float(np.percentile(rand["totals"], 90)), 1),
                                               p10=round(float(np.percentile(rand["totals"], 10)), 1),
                                               avg_total_mid_R=round(float(np.mean(rand["mid"])), 1))
    results["randomminute_2R_f10"] = dict(runs=30, avg_total_net_R=round(float(np.mean(rand_f10["totals"])), 1),
                                          p90=round(float(np.percentile(rand_f10["totals"], 90)), 1),
                                          p10=round(float(np.percentile(rand_f10["totals"], 10)), 1))

    # distribution of the 09:30 range (sanity vs FxBacktest medians)
    orb_ranges = []
    for d, g in days.items():
        rb = g[g["mod"] == ORB_BAR]
        if not rb.empty:
            orb_ranges.append(float(rb.iloc[0].high - rb.iloc[0].low))
    orb_ranges = pd.Series(orb_ranges)
    results["orb_range_stats"] = dict(
        n=int(len(orb_ranges)), median=round(float(orb_ranges.median()), 2),
        p25=round(float(orb_ranges.quantile(.25)), 2), p75=round(float(orb_ranges.quantile(.75)), 2),
        median_last12m=round(float(orb_ranges[-252:].median()), 2))

    with open("/home/user/PostHog/research/results/orb_summary.json", "w") as f:
        json.dump(results, f, indent=2)
    print(json.dumps(results, indent=2))

if __name__ == "__main__":
    main()
