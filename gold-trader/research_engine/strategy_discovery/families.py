#!/usr/bin/env python3
"""
strategy_discovery/families.py

Four parameterized strategy families (one per market condition). Each family:
  - suggest(trial)      Optuna parameter sampling (conditional by mode)
  - generate(p, feats)  causal market-entry signals for the generic engine

Signals are decided at a 15m bar CLOSE using only completed-bar features;
entry fills at the next bar's first M1 (engine). Stop/target are absolute
prices from signal-bar structure (causal). Regime-probability gates use the
Phase-2 HGB probabilities (P_TREND / P_RANGE / P_HIGH_VOL / P_LOW_VOL),
recomputed for all bars in run_phase3 (train-split fit, seed-fixed).

Targets from the spec are tracked, not forced: every family reports WR /
realized-RR / PF vs the acceptance bars (WR≥50%, RR≥2.0, PF≥1.5) honestly.
"""
import numpy as np
import pandas as pd

HOUR = 3600


def _refs(f, n):
    """Prior-N-bar high/low excluding current bar (causal)."""
    hi = f["high"].rolling(n).max().shift(1).to_numpy()
    lo = f["low"].rolling(n).min().shift(1).to_numpy()
    return hi, lo


def _emit(f, mask_long, mask_short, stop_long, stop_short, rr, max_hold_h, meta):
    out = []
    close_ts = f["close_ts"].to_numpy()
    close = f["close"].to_numpy(float)
    hour = f["hour_utc"].to_numpy(float)
    for side, mask, stops in ((1, mask_long, stop_long), (-1, mask_short, stop_short)):
        idxs = np.flatnonzero(mask)
        for i in idxs:
            anchor = close[i]
            stop = stops[i]
            if not np.isfinite(stop) or (side > 0 and stop >= anchor) or (side < 0 and stop <= anchor):
                continue
            R = abs(anchor - stop)
            out.append({
                "ts": int(close_ts[i]), "side": side, "entry_type": "market",
                "fill_from": int(close_ts[i]), "valid_to": None,
                "stop": float(stop), "target": float(anchor + side * rr * R),
                "max_hold_sec": int(max_hold_h * 3600), "flat_ts": None,
                "meta": {"family": meta, "hour": round(float(hour[i]), 2)},
            })
    out.sort(key=lambda s: s["ts"])
    return out


def _hour_mask(f, p):
    h = f["hour_utc"].to_numpy(float)
    return (h >= p["h0"]) & (h < p["h1"])


def _gate(f, col, theta):
    if theta <= 0 or col not in f:
        return np.ones(len(f), dtype=bool)
    return f[col].to_numpy(float) >= theta


# ---------------------------------------------------------------- TREND ----
def trend():
    def suggest(t):
        p = {"mode": t.suggest_int("mode", 0, 1),
             "adx_min": t.suggest_float("adx_min", 15, 38),
             "gap_min": t.suggest_float("gap_min", 0.0, 1.2),
             "stop_atr": t.suggest_float("stop_atr", 0.8, 2.6),
             "rr": t.suggest_float("rr", 1.8, 3.6),
             "max_hold_h": t.suggest_float("max_hold_h", 2, 14),
             "gate": t.suggest_float("gate", 0.0, 0.6),
             "h0": t.suggest_int("h0", 0, 20), "h1": t.suggest_int("h1", 4, 24)}
        if p["mode"] == 0:
            p["n_break"] = t.suggest_int("n_break", 8, 40)
            p["mom_min"] = t.suggest_float("mom_min", 0.0, 2.5)
            p["rsi_lo"] = 0.0
        else:
            p["touch_band"] = t.suggest_float("touch_band", 0.0, 0.6)
            p["rsi_lo"] = t.suggest_float("rsi_lo", 25, 48)
            p["rsi_hi"] = t.suggest_float("rsi_hi", 50, 70)
            p["n_break"] = 20; p["mom_min"] = 0.0
        return p

    def generate(p, f):
        gate = _gate(f, "P_TREND", p["gate"]) | _gate(f, "P_HIGH_VOL", p["gate"])
        hm = _hour_mask(f, p) & gate & (f["adx"].to_numpy(float) >= p["adx_min"])
        gap = f["gap_ema20_50_atr"].to_numpy(float)
        atr = f["atr"].to_numpy(float); close = f["close"].to_numpy(float)
        low3 = f["low"].rolling(3).min().shift(0).to_numpy()
        high3 = f["high"].rolling(3).max().to_numpy()
        if p["mode"] == 0:  # momentum breakout of prior-N extreme
            hi_n, lo_n = _refs(f, int(p["n_break"]))
            mom = f["ret16_atr"].to_numpy(float)
            ml = hm & (close > hi_n) & (gap >= p["gap_min"]) & (mom >= p["mom_min"])
            ms = hm & (close < lo_n) & (gap <= -p["gap_min"]) & (mom <= -p["mom_min"])
            sl = np.minimum(lo_n, close - p["stop_atr"] * atr)
            ss = np.maximum(hi_n, close + p["stop_atr"] * atr)
        else:               # pullback to EMA20 in trend direction + rejection
            ema20 = f["ema20"].to_numpy(float)
            rsi = f["rsi"].to_numpy(float)
            copen = f["open"].to_numpy(float)
            up_trend = (f["h1_trend"].to_numpy() > 0) & (gap >= p["gap_min"])
            dn_trend = (f["h1_trend"].to_numpy() < 0) & (gap <= -p["gap_min"])
            touched_l = f["low"].to_numpy(float) <= ema20 + p["touch_band"] * atr
            touched_s = f["high"].to_numpy(float) >= ema20 - p["touch_band"] * atr
            ml = hm & up_trend & touched_l & (close > ema20) & (close > copen) & \
                (rsi >= p["rsi_lo"]) & (rsi <= p["rsi_hi"])
            ms = hm & dn_trend & touched_s & (close < ema20) & (close < copen) & \
                (rsi <= 100 - p["rsi_lo"]) & (rsi >= 100 - p["rsi_hi"])
            sl = np.minimum(low3, close - p["stop_atr"] * atr)
            ss = np.maximum(high3, close + p["stop_atr"] * atr)
        return _emit(f, ml, ms, sl, ss, p["rr"], p["max_hold_h"], "TREND")

    return suggest, generate


# ---------------------------------------------------------------- RANGE ----
def range_():
    def suggest(t):
        p = {"mode": t.suggest_int("mode", 0, 1),
             "k_atr": t.suggest_float("k_atr", 1.1, 3.0),
             "buf_atr": t.suggest_float("buf_atr", 0.05, 0.9),
             "rr": t.suggest_float("rr", 1.2, 2.6),
             "tgt_mode": t.suggest_int("tgt_mode", 0, 1),
             "max_hold_h": t.suggest_float("max_hold_h", 1, 8),
             "gate": t.suggest_float("gate", 0.0, 0.6),
             "h0": t.suggest_int("h0", 0, 20), "h1": t.suggest_int("h1", 4, 24)}
        if p["mode"] == 0:
            p["rsi_ext"] = t.suggest_float("rsi_ext", 22, 42)
            p["confirm"] = t.suggest_int("confirm", 0, 1)
            p["n_sweep"] = 20
        else:
            p["n_sweep"] = t.suggest_int("n_sweep", 10, 36)
            p["margin_atr"] = t.suggest_float("margin_atr", 0.0, 0.8)
            p["rsi_ext"] = 50.0; p["confirm"] = 0
        return p

    def generate(p, f):
        hm = _hour_mask(f, p) & _gate(f, "P_RANGE", p["gate"])
        atr = f["atr"].to_numpy(float); close = f["close"].to_numpy(float)
        hi = f["high"].to_numpy(float); lo = f["low"].to_numpy(float)
        copen = f["open"].to_numpy(float)
        if p["mode"] == 0:  # fade EMA20 stretch + RSI extreme
            dist = f["close_vs_ema20_atr"].to_numpy(float)
            rsi = f["rsi"].to_numpy(float)
            conf_l = (close > copen) if p["confirm"] else np.ones(len(f), bool)
            conf_s = (close < copen) if p["confirm"] else np.ones(len(f), bool)
            ml = hm & (dist <= -p["k_atr"]) & (rsi <= p["rsi_ext"]) & conf_l
            ms = hm & (dist >= p["k_atr"]) & (rsi >= 100 - p["rsi_ext"]) & conf_s
            sl = lo - p["buf_atr"] * atr
            ss = hi + p["buf_atr"] * atr
        else:               # false breakout: sweep prior-N extreme, close back inside
            hi_n, lo_n = _refs(f, int(p["n_sweep"]))
            inside_s = close < hi_n - p["margin_atr"] * atr
            inside_l = close > lo_n + p["margin_atr"] * atr
            ml = hm & (lo < lo_n) & inside_l
            ms = hm & (hi > hi_n) & inside_s
            sl = lo - p["buf_atr"] * atr
            ss = hi + p["buf_atr"] * atr
        if p.get("tgt_mode", 0) == 1:   # target = EMA20 at signal bar (mean-reversion objective)
            sigs = _emit(f, ml, ms, sl, ss, p["rr"], p["max_hold_h"], "RANGE")
            ema20 = f["ema20"].to_numpy(float)
            cmap = {int(c): (float(cl), float(e)) for c, cl, e in
                    zip(f["close_ts"], close, ema20)}
            kept = []
            for s in sigs:
                cl, e20 = cmap[s["ts"]]
                dist_t = s["side"] * (e20 - cl)          # profit distance to EMA20
                r_stop = abs(cl - s["stop"])
                if dist_t >= 0.3 * r_stop and dist_t > 0:
                    s["target"] = float(e20)
                    kept.append(s)
            return kept
        return _emit(f, ml, ms, sl, ss, p["rr"], p["max_hold_h"], "RANGE")

    return suggest, generate


# -------------------------------------------------------------- HIGH_VOL ----
def high_vol():
    def suggest(t):
        return {"atr_pct_min": t.suggest_float("atr_pct_min", 0.55, 0.92),
                "range_k": t.suggest_float("range_k", 1.0, 2.4),
                "mom_min": t.suggest_float("mom_min", 0.3, 3.0),
                "gap_min": t.suggest_float("gap_min", 0.0, 0.9),
                "stop_atr": t.suggest_float("stop_atr", 1.0, 2.6),
                "rr": t.suggest_float("rr", 1.9, 3.6),
                "max_hold_h": t.suggest_float("max_hold_h", 2, 16),
                "gate": t.suggest_float("gate", 0.0, 0.6),
                "h0": t.suggest_int("h0", 0, 20), "h1": t.suggest_int("h1", 4, 24)}

    def generate(p, f):
        hm = _hour_mask(f, p) & _gate(f, "P_HIGH_VOL", p["gate"])
        atr = f["atr"].to_numpy(float); close = f["close"].to_numpy(float)
        hi = f["high"].to_numpy(float); lo = f["low"].to_numpy(float)
        copen = f["open"].to_numpy(float)
        gap = f["gap_ema20_50_atr"].to_numpy(float)
        mom = f["ret16_atr"].to_numpy(float)
        expanded = (hi - lo) >= p["range_k"] * atr
        ext = f["atr_pct"].to_numpy(float) >= p["atr_pct_min"]
        ml = hm & ext & expanded & (close > copen) & (mom >= p["mom_min"]) & (gap >= p["gap_min"])
        ms = hm & ext & expanded & (close < copen) & (mom <= -p["mom_min"]) & (gap <= -p["gap_min"])
        sl = np.minimum(lo, close - p["stop_atr"] * atr)
        ss = np.maximum(hi, close + p["stop_atr"] * atr)
        return _emit(f, ml, ms, sl, ss, p["rr"], p["max_hold_h"], "HIGH_VOL")

    return suggest, generate


# --------------------------------------------------------------- LOW_VOL ----
def low_vol():
    def suggest(t):
        return {"bbw_max": t.suggest_float("bbw_max", 0.05, 0.45),
                "atr_pct_max": t.suggest_float("atr_pct_max", 0.15, 0.55),
                "n_break": t.suggest_int("n_break", 8, 36),
                "act_min": t.suggest_float("act_min", 0.7, 2.6),
                "stop_mode": t.suggest_int("stop_mode", 0, 1),
                "stop_atr": t.suggest_float("stop_atr", 0.6, 1.8),
                "buf_atr": t.suggest_float("buf_atr", 0.0, 0.6),
                "rr": t.suggest_float("rr", 1.9, 3.6),
                "max_hold_h": t.suggest_float("max_hold_h", 2, 14),
                "gate": t.suggest_float("gate", 0.0, 0.6),
                "h0": t.suggest_int("h0", 0, 20), "h1": t.suggest_int("h1", 4, 24)}

    def generate(p, f):
        hm = _hour_mask(f, p) & _gate(f, "P_LOW_VOL", p["gate"])
        atr = f["atr"].to_numpy(float); close = f["close"].to_numpy(float)
        bbw = f["bbw_pct"].to_numpy(float)
        ap = f["atr_pct"].to_numpy(float)
        act = f["activity_ratio"].to_numpy(float)
        hi_n, lo_n = _refs(f, int(p["n_break"]))
        squeezed = (bbw <= p["bbw_max"]) & (ap <= p["atr_pct_max"])
        ml = hm & squeezed & (close > hi_n) & (act >= p["act_min"])
        ms = hm & squeezed & (close < lo_n) & (act >= p["act_min"])
        if p["stop_mode"] == 0:      # opposite range edge
            sl = lo_n - p["buf_atr"] * atr
            ss = hi_n + p["buf_atr"] * atr
        else:                        # ATR stop
            sl = close - p["stop_atr"] * atr
            ss = close + p["stop_atr"] * atr
        return _emit(f, ml, ms, sl, ss, p["rr"], p["max_hold_h"], "LOW_VOL")

    return suggest, generate


FAMILIES = {"TREND": trend(), "RANGE": range_(), "HIGH_VOL": high_vol(), "LOW_VOL": low_vol()}
