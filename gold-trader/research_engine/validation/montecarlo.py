#!/usr/bin/env python3
"""
validation/montecarlo.py — Monte Carlo uncertainty on out-of-sample trades.

Two resampling schemes (10,000 sims each, seed-fixed):
  IID bootstrap   : resample individual trades — assumes independence
  Monthly blocks  : resample whole months of trades — preserves regime
                    clustering (the honest, wider interval)
Reports total-R percentiles, P(total>0), max-DD_R percentiles, WR interval.
"""
import numpy as np


def _drawdown_paths(mat):
    """mat: (sims, n) pnl_r. Returns per-sim max drawdown in R."""
    curve = np.cumsum(mat, axis=1)
    eq = np.concatenate([np.zeros((mat.shape[0], 1)), curve], axis=1)
    peak = np.maximum.accumulate(eq, axis=1)
    return (peak - eq).max(axis=1)


def mc_report(trades, sims=10000, seed=42):
    rs = np.array([t["pnl_r"] for t in trades], dtype=float)
    if len(rs) < 10:
        return {"n": len(rs), "note": "too few OOS trades for Monte Carlo"}
    rng = np.random.default_rng(seed)
    out = {"n": len(rs)}
    # IID bootstrap
    idx = rng.integers(0, len(rs), size=(sims, len(rs)))
    mat = rs[idx]
    tot = mat.sum(axis=1)
    dd = _drawdown_paths(mat)
    out["iid"] = {
        "totalR_p05": round(float(np.percentile(tot, 5)), 1),
        "totalR_p25": round(float(np.percentile(tot, 25)), 1),
        "totalR_median": round(float(np.median(tot)), 1),
        "totalR_p75": round(float(np.percentile(tot, 75)), 1),
        "totalR_p95": round(float(np.percentile(tot, 95)), 1),
        "p_total_positive": round(float((tot > 0).mean()), 3),
        "maxddR_p50": round(float(np.median(dd)), 1),
        "maxddR_p95": round(float(np.percentile(dd, 95)), 1),
    }
    # monthly block bootstrap
    months = {}
    for t in trades:
        from datetime import datetime, timezone
        key = datetime.fromtimestamp(t["entry_ts"], timezone.utc).strftime("%Y-%m")
        months.setdefault(key, []).append(t["pnl_r"])
    blocks = list(months.values())
    if len(blocks) >= 6:
        tot_b, dd_b = [], []
        for _ in range(sims):
            pick = rng.integers(0, len(blocks), size=len(blocks))
            seq = np.concatenate([blocks[i] for i in pick])
            tot_b.append(seq.sum())
            curve = np.cumsum(seq)
            eq = np.r_[0.0, curve]
            dd_b.append(float(np.max(np.maximum.accumulate(eq) - eq)))
        tot_b, dd_b = np.array(tot_b), np.array(dd_b)
        out["monthly_blocks"] = {
            "months": len(blocks),
            "totalR_p05": round(float(np.percentile(tot_b, 5)), 1),
            "totalR_median": round(float(np.median(tot_b)), 1),
            "totalR_p95": round(float(np.percentile(tot_b, 95)), 1),
            "p_total_positive": round(float((tot_b > 0).mean()), 3),
            "maxddR_p95": round(float(np.percentile(dd_b, 95)), 1),
        }
    return out
