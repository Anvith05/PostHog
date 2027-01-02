#!/usr/bin/env python3
"""
research_engine/features/features.py

Candle aggregation (M1 -> 5m/15m/30m/1h/4h, UTC epoch-floor buckets) and
CAUSAL feature extraction for strategy research.

Causality contract: every feature value stamped at bar t uses only candles
that have CLOSED by t (rolling/shifted computations, HTF context via
merge_asof on completed HTF bars). Regime labels (training targets) are the
ONLY place future data appears, and splits purge label windows (see
regime_detection/labels.py).

Features per 15m bar (decision timeframe; other TFs derived for context):
  trend   : ema20/50/200 gaps in ATR units, ADX14, efficiency ratio (16-bar),
            ret_4h in ATR, HH/HL structure flags, dist to 20-bar high/low (ATR)
  vol     : ATR14, ATR rolling percentile (1000 bars), Bollinger width(20,2)
            + its percentile, realized vol (16-bar logret stdev) + percentile,
            compression = bb_width / atr
  momentum: RSI14, ret_1h/ret_4h %, ROC16 in ATR
  activity: ticks/bar vs trailing median, mean spread & spread percentile
  session : UTC hour, asian/london/ny/overlap flags (approximate UTC windows;
            DST-aware NY timing handled in session analysis, phase 4)
  HTF     : 1h & 4h EMA20-vs-50 trend flag + EMA20 slope (completed bars only)

No volume/order-book fields exist in the tick data; tick count is the only
activity proxy. Bars are UTC-aligned (documented simplification; broker
day-boundary is NY 17:00 ET — session analysis applies ET conversion).
"""
import glob
import json
import os
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

NY = ZoneInfo("America/New_York")
FEATURES_JSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "feature_list.json")

M1_COLS = ["timestamp", "bo", "bh", "bl", "bc", "ao", "ah", "al", "ac", "n"]


def load_all_m1(proc_dir):
    """All weekly M1 parquets -> one sorted frame (dedup on timestamp)."""
    files = sorted(glob.glob(os.path.join(proc_dir, "m1-*.parquet")))
    if not files:
        raise FileNotFoundError(f"no M1 parquets in {proc_dir}")
    df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    df = df[M1_COLS].copy()
    df["timestamp"] = pd.to_numeric(df["timestamp"]).astype("int64")
    df = df.sort_values("timestamp").drop_duplicates("timestamp", keep="first")
    # processed parquets store epoch MINUTES (see download_manager/validator);
    # normalize to epoch SECONDS for all downstream bucketing/datetimes.
    df["timestamp"] = df["timestamp"] * 60
    return df.reset_index(drop=True)


def resample(m1, minutes):
    """M1 bid/ask -> minutes-bucket candles (epoch-floor, UTC)."""
    b = (m1["timestamp"] // (minutes * 60)) * (minutes * 60)
    g = m1.groupby(b)
    out = pd.DataFrame({
        "open": g["bo"].first(), "high": g["bh"].max(), "low": g["bl"].min(),
        "close": g["bc"].last(), "ask_close": g["ac"].last(),
        "ticks": g["n"].sum(), "bars": g.size(),
        "spread_mean": (m1.assign(s=m1["ao"] - m1["bo"]).groupby(b)["s"].mean()),
    }).reset_index().rename(columns={"timestamp": "open_ts"})
    out["close_ts"] = out["open_ts"] + minutes * 60
    return out.sort_values("open_ts").reset_index(drop=True)


def _ewm(s, span):
    return s.ewm(alpha=1.0 / span, adjust=False).mean()


def indicators(c):
    """Causal indicators on a candle frame (open/high/low/close). Returns frame+cols."""
    c = c.copy()
    cl, hi, lo = c["close"], c["high"], c["low"]
    prev_close = cl.shift(1)
    tr = pd.concat([(hi - lo).abs(), (hi - prev_close).abs(), (lo - prev_close).abs()], axis=1).max(axis=1)
    c["atr"] = _ewm(tr, 14)
    up, dn = hi.diff(), -lo.diff()
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    pdi = 100 * _ewm(pd.Series(pdm, index=c.index), 14) / c["atr"]
    mdi = 100 * _ewm(pd.Series(mdm, index=c.index), 14) / c["atr"]
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    c["adx"] = _ewm(dx, 14)
    for n in (20, 50, 200):
        c[f"ema{n}"] = _ewm(cl, n)
    mid = cl.rolling(20).mean()
    sd = cl.rolling(20).std()
    c["bb_width"] = (4 * sd) / mid                      # (upper-lower)/mid, 2-sigma
    c["compression"] = c["bb_width"] * cl / c["atr"]    # width in ATR units
    d = cl.diff()
    rs = d.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean() / \
        d.clip(upper=0).abs().ewm(alpha=1 / 14, adjust=False).mean().replace(0, np.nan)
    c["rsi"] = 100 - 100 / (1 + rs)
    logret = np.log(cl / prev_close)
    c["rv16"] = logret.rolling(16).std()
    delta16 = cl - cl.shift(16)
    path16 = d.abs().rolling(16).sum()
    c["eff_ratio16"] = delta16.abs() / path16.replace(0, np.nan)
    c["ret16_atr"] = delta16 / c["atr"]
    c["ret_1h_pct"] = (cl / cl.shift(4) - 1) * 100
    c["ret_4h_pct"] = (cl / cl.shift(16) - 1) * 100
    hi20 = hi.rolling(20).max().shift(1)
    lo20 = lo.rolling(20).min().shift(1)
    c["dist_high20_atr"] = (cl - hi20) / c["atr"]
    c["dist_low20_atr"] = (lo20 - cl) / c["atr"]
    c["hh"] = (hi > hi.rolling(5).max().shift(1)).astype(int)
    c["ll"] = (lo < lo.rolling(5).min().shift(1)).astype(int)
    # trailing percentiles (how extreme is vol RIGHT NOW vs last ~1000 bars)
    for col, name in (("atr", "atr_pct"), ("bb_width", "bbw_pct"), ("rv16", "rv_pct")):
        c[name] = c[col].rolling(1000, min_periods=200).rank(pct=True)
    tick_med = c["ticks"].rolling(96, min_periods=24).median()
    c["activity_ratio"] = c["ticks"] / tick_med.replace(0, np.nan)
    c["spread_pct"] = c["spread_mean"].rolling(1000, min_periods=200).rank(pct=True)
    return c


def htf_context(base15, m1, minutes, prefix):
    """Completed HTF candle context merged causally (available at HTF close)."""
    htf = indicators(resample(m1, minutes))
    htf["trend_flag"] = np.sign(htf["ema20"] - htf["ema50"]).fillna(0).astype(int)
    htf["ema20_slope_atr"] = (htf["ema20"] - htf["ema20"].shift(3)) / htf["atr"]
    htf = htf[["close_ts", "trend_flag", "ema20_slope_atr"]].rename(
        columns={"trend_flag": f"{prefix}_trend", "ema20_slope_atr": f"{prefix}_slope"})
    merged = pd.merge_asof(base15.sort_values("close_ts"), htf.sort_values("close_ts"),
                           on="close_ts", direction="backward")
    return merged


def session_flags(df):
    ts = pd.to_datetime(df["open_ts"], unit="s", utc=True)
    hour = ts.dt.hour + ts.dt.minute / 60.0
    df["hour_utc"] = hour
    df["is_asian"] = ((hour >= 0) & (hour < 8)).astype(int)
    df["is_london"] = ((hour >= 7) & (hour < 16)).astype(int)
    df["is_ny"] = ((hour >= 12.5) & (hour < 21)).astype(int)
    df["is_overlap"] = ((hour >= 12.5) & (hour < 16)).astype(int)
    ny_hour = ts.dt.tz_convert(NY).dt.hour + ts.dt.tz_convert(NY).dt.minute / 60.0
    df["hour_ny"] = ny_hour
    return df


FEATURE_COLS = [
    "adx", "atr_pct", "bbw_pct", "rv_pct", "compression", "rsi", "eff_ratio16",
    "ret16_atr", "ret_1h_pct", "ret_4h_pct", "dist_high20_atr", "dist_low20_atr",
    "hh", "ll", "activity_ratio", "spread_mean", "spread_pct",
    "gap_ema20_50_atr", "gap_ema50_200_atr", "close_vs_ema20_atr",
    "hour_utc", "is_asian", "is_london", "is_ny", "is_overlap",
    "h1_trend", "h1_slope", "h4_trend", "h4_slope",
]


def build_features(m1):
    """15m decision bars with all causal features (warmup rows included; caller drops NaN)."""
    c15 = indicators(resample(m1, 15))
    c15["gap_ema20_50_atr"] = (c15["ema20"] - c15["ema50"]) / c15["atr"]
    c15["gap_ema50_200_atr"] = (c15["ema50"] - c15["ema200"]) / c15["atr"]
    c15["close_vs_ema20_atr"] = (c15["close"] - c15["ema20"]) / c15["atr"]
    c15 = htf_context(c15, m1, 60, "h1")
    c15 = htf_context(c15, m1, 240, "h4")
    c15 = session_flags(c15)
    cols = ["open_ts", "close_ts", "open", "high", "low", "close", "ask_close",
            "ticks", "bars", "spread_mean", "atr", "ema20", "ema50"] \
        + [c for c in FEATURE_COLS if c not in ("spread_mean",)]
    out = c15[cols].copy()
    out["dt"] = pd.to_datetime(out["open_ts"], unit="s", utc=True)
    return out.sort_values("open_ts").reset_index(drop=True)


def write_feature_list(extra=None):
    doc = {
        "decision_timeframe": "15m bars (UTC epoch-floor); signals evaluated at bar close, "
                              "entries simulated on M1 bid/ask in phase 3+",
        "features": FEATURE_COLS,
        "definitions": {
            "adx/atr/bbw/rv_pct": "trailing-1000-bar percentile ranks (causal)",
            "compression": "Bollinger width (20,2) expressed in ATR units",
            "eff_ratio16": "|close_t - close_t-16| / sum|Δclose| over 16 bars (trend efficiency)",
            "ret16_atr": "16-bar return in ATR units",
            "dist_high20_atr": "distance below prior-20-bar high, ATR units (negative = breakout)",
            "activity_ratio": "ticks this bar / trailing-96-bar median ticks",
            "h1_trend/h4_trend": "sign(EMA20-EMA50) of last COMPLETED 1h/4h candle",
            "session flags": "approximate UTC windows (asian 00-08, london 07-16, ny 12:30-21)",
        },
        "notes": ["No volume/order-book data exists in tick files; tick count is the activity proxy.",
                  "All features causal at bar close; only regime LABELS use future data (purged splits)."],
    }
    if extra:
        doc.update(extra)
    with open(FEATURES_JSON, "w") as f:
        json.dump(doc, f, indent=1)
    return FEATURES_JSON
