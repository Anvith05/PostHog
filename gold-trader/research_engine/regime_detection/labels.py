#!/usr/bin/env python3
"""
research_engine/regime_detection/labels.py

Ground-truth regime labels from the FUTURE 4h window (16 x 15m bars) — used
ONLY as supervised-learning targets, never as features.

Label logic (two axes -> four mutually exclusive classes):
  vol axis : forward realized vol (stdev of 15m log returns, next 16 bars)
             vs trailing 1000-bar quantiles of realized vol (all causal):
               >= q70 -> HIGH_VOL ; <= q30 -> LOW_VOL
  trend axis (mid-vol only): efficiency ratio of the forward path
               ER = |close(t+16)-close(t)| / Σ|Δclose| >= 0.35 -> TREND
               else                                           -> RANGE

Splits are chronological with PURGING: a training row is dropped if its
label window extends into the next split (16 bars = 4h embargo).
"""
import numpy as np
import pandas as pd

HORIZON = 16            # 16 x 15m = 4h label window
ER_TREND = 0.35
CLASSES = ["TREND", "RANGE", "HIGH_VOL", "LOW_VOL"]


def make_labels(bars):
    """bars: 15m frame with close + rv16. Returns label array (NaN beyond horizon)."""
    cl = bars["close"].to_numpy(dtype=float)
    logret = np.log(cl[1:] / cl[:-1])
    lr = pd.Series(np.r_[np.nan, logret])
    rv = lr.rolling(16).std().to_numpy()                 # realized vol ending at t
    n = len(bars)
    fwd_rv = np.full(n, np.nan)
    er = np.full(n, np.nan)
    for t in range(n - HORIZON):
        seg_rv = rv[t + 1: t + HORIZON + 1]
        if np.isnan(seg_rv).any():
            continue
        fwd_rv[t] = seg_rv.mean()
        path = np.abs(np.diff(cl[t: t + HORIZON + 1])).sum()
        er[t] = abs(cl[t + HORIZON] - cl[t]) / path if path > 0 else np.nan
    rv_s = pd.Series(rv, index=bars.index)
    q30 = rv_s.rolling(1000, min_periods=200).quantile(0.30).to_numpy()
    q70 = rv_s.rolling(1000, min_periods=200).quantile(0.70).to_numpy()
    labels = np.full(n, None, dtype=object)
    for t in range(n):
        if np.isnan(fwd_rv[t]) or np.isnan(q30[t]) or np.isnan(er[t]):
            continue
        if fwd_rv[t] >= q70[t]:
            labels[t] = "HIGH_VOL"
        elif fwd_rv[t] <= q30[t]:
            labels[t] = "LOW_VOL"
        elif er[t] >= ER_TREND:
            labels[t] = "TREND"
        else:
            labels[t] = "RANGE"
    return labels, er, fwd_rv


def chronological_splits(dt_index, horizon_bars=HORIZON):
    """train < 2025-07-01 <= valid < 2026-01-01 <= test, with purge at boundaries."""
    idx = pd.DatetimeIndex(dt_index)
    n = len(idx)
    t_valid = idx.searchsorted(pd.Timestamp("2025-07-01", tz="UTC"))
    t_test = idx.searchsorted(pd.Timestamp("2026-01-01", tz="UTC"))
    train_idx = np.arange(0, max(0, t_valid - horizon_bars))
    valid_idx = np.arange(t_valid, max(t_valid, t_test - horizon_bars))
    test_idx = np.arange(t_test, n - horizon_bars)
    return {"train": train_idx, "valid": valid_idx, "test": test_idx}
