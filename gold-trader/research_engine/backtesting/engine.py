#!/usr/bin/env python3
"""
research_engine/backtesting/engine.py

Generic event-driven backtester for strategy research (spec §10/§15C).

Execution realism:
  - market entries fill at the NEXT M1 open: ask for longs, bid for shorts
    (real per-tick spread from the dataset, never a fixed assumption)
  - limit-zone entries fill at the zone edge on the first M1 touch;
    a minute that both touches and breaches the invalidation level = NO fill
    (pessimistic, mirrors candle-close semantics)
  - exits evaluated on M1 BID extremes (bid high/low); stop-first when both
    stop and target fall inside the same minute (pessimistic ordering)
  - slippage $/oz per side + commission $/oz at exit, both configurable
  - one position at a time; signals stamped while a position is open are
    skipped (no pyramiding, no overlapping trades)
  - optional max trades per GMT day, per-signal flat-by timestamp,
    per-signal max holding time

Speed: signals are processed sequentially and exits are located with
vectorized slice searches (no per-minute python loop), so hundreds of
Optuna trials are feasible. Signals must be causal (decision bars closed);
the engine only ever looks forward from a fill.

Signal dict fields:
  ts          decision-bar close time (epoch s) — eligibility & ordering
  side        +1 long / -1 short
  entry_type  'market' | 'limit'
  fill_from   earliest fill time (epoch s)
  valid_to    limit expiry (epoch s) or None
  stop        absolute stop price
  target      absolute target price
  zone_lo/hi, invalid   limit-zone geometry (limit entries)
  max_hold_sec, flat_ts optional exit bound
  meta        arbitrary tags carried into the trade record
"""
import numpy as np


class Cfg:
    def __init__(self, slippage=0.05, commission=0.06, risk_pct=0.01,
                 base_equity=5000.0, max_per_day=None):
        self.slippage = slippage
        self.commission = commission
        self.risk_pct = risk_pct
        self.base_equity = base_equity
        self.max_per_day = max_per_day


class M1:
    """Columnar M1 bid/ask arrays (epoch seconds)."""
    def __init__(self, df):
        self.ts = df["timestamp"].to_numpy(np.int64)
        self.bo = df["bo"].to_numpy(float); self.bh = df["bh"].to_numpy(float)
        self.bl = df["bl"].to_numpy(float); self.bc = df["bc"].to_numpy(float)
        self.ao = df["ao"].to_numpy(float); self.ah = df["ah"].to_numpy(float)
        self.al = df["al"].to_numpy(float); self.ac = df["ac"].to_numpy(float)
        self.n = len(self.ts)

    def idx_at(self, epoch_s):
        return int(np.searchsorted(self.ts, epoch_s))


def _first(mask):
    idx = np.flatnonzero(mask)
    return int(idx[0]) if len(idx) else None


def run_backtest(m1, signals, cfg=None):
    cfg = cfg or Cfg()
    equity = cfg.base_equity
    trades = []
    free_time = -1
    day_counts = {}
    for s in signals:
        if s["ts"] < free_time:
            continue
        day = int(s["fill_from"] // 86400)
        if cfg.max_per_day is not None and day_counts.get(day, 0) >= cfg.max_per_day:
            continue
        side = s["side"]
        # ---- fill ----
        if s["entry_type"] == "market":
            fi = m1.idx_at(s["fill_from"])
            if fi >= m1.n:
                break
            entry_px = m1.ao[fi] if side > 0 else m1.bo[fi]
            entry_ts = int(m1.ts[fi])
        else:  # limit zone
            w0 = m1.idx_at(max(s["fill_from"], free_time + 1))
            w1 = m1.idx_at(s["valid_to"]) if s.get("valid_to") else m1.n
            if w0 >= w1 or w0 >= m1.n:
                continue
            w1 = min(w1, m1.n)
            if side > 0:
                touch = _first(m1.bl[w0:w1] <= s["zone_hi"])
                inval = _first(m1.bl[w0:w1] < s["invalid"])
                entry_px = s["zone_hi"]
            else:
                touch = _first(m1.bh[w0:w1] >= s["zone_lo"])
                inval = _first(m1.bh[w0:w1] > s["invalid"])
                entry_px = s["zone_lo"]
            if touch is None or (inval is not None and inval <= touch):
                continue
            fi = w0 + touch
            entry_ts = int(m1.ts[fi])
        stop, target = s["stop"], s["target"]
        # ---- exit search ----
        end_ts = entry_ts + int(s.get("max_hold_sec", 4 * 3600))
        if s.get("flat_ts"):
            end_ts = min(end_ts, int(s["flat_ts"]))
        ei = m1.idx_at(end_ts)
        if ei <= fi:
            ei = fi + 1
        ei = min(ei, m1.n)
        if side > 0:
            si = _first(m1.bl[fi:ei] <= stop)
            ti = _first(m1.bh[fi:ei] >= target)
        else:
            si = _first(m1.bh[fi:ei] >= stop)
            ti = _first(m1.bl[fi:ei] <= target)
        if si is not None and (ti is None or si <= ti):
            exit_px, reason, exit_ts = stop, "stop", int(m1.ts[fi + si]) + 60
        elif ti is not None:
            exit_px, reason, exit_ts = target, "target", int(m1.ts[fi + ti]) + 60
        else:
            exit_px, reason = float(m1.bc[ei - 1]), "time"
            exit_ts = int(m1.ts[ei - 1]) + 60
        # ---- economics ----
        slip = cfg.slippage
        entry_eff = entry_px + side * slip
        exit_eff = exit_px - side * slip
        r_dist = abs(entry_px - stop)
        if r_dist <= 0:
            continue
        pnl_px = side * (exit_eff - entry_eff)
        pnl_r = pnl_px / r_dist
        oz = (cfg.risk_pct * equity) / r_dist
        pnl_usd = round(pnl_px * oz - cfg.commission * oz, 2)
        equity = round(equity + pnl_usd, 2)
        day_counts[day] = day_counts.get(day, 0) + 1
        free_time = exit_ts
        trades.append({
            "entry_ts": entry_ts, "exit_ts": exit_ts,
            "side": "BUY" if side > 0 else "SELL",
            "entry": round(float(entry_px), 3), "stop": round(float(stop), 3),
            "target": round(float(target), 3), "exit_px": round(float(exit_px), 3),
            "reason": reason, "r_dist": round(float(r_dist), 3),
            "pnl_r": round(float(pnl_r), 4), "pnl_usd": pnl_usd, "oz": round(float(oz), 3),
            "equity_after": equity, "hold_min": (exit_ts - entry_ts) // 60,
            **{f"m_{k}": v for k, v in (s.get("meta") or {}).items()},
        })
    return trades, equity


def metrics(trades, cfg=None):
    """WR / PF / expectancy / drawdowns from a trade list (R and $ based)."""
    if not trades:
        return {"n": 0, "wr": 0.0, "pf_r": 0.0, "pf_usd": 0.0, "exp_r": 0.0,
                "sum_r": 0.0, "net_usd": 0.0, "maxdd_r": 0.0, "maxdd_usd": 0.0,
                "avg_hold_min": 0.0, "realized_rr": 0.0}
    rs = np.array([t["pnl_r"] for t in trades])
    usd = np.array([t["pnl_usd"] for t in trades])
    gw_r, gl_r = rs[rs > 0].sum(), -rs[rs <= 0].sum()
    gw_u, gl_u = usd[usd > 0].sum(), -usd[usd <= 0].sum()

    def maxdd(x):
        curve = np.cumsum(x)
        peak = np.maximum.accumulate(np.r_[0.0, curve])[:-1] if len(curve) > 1 else np.array([0.0])
        eq = np.r_[0.0, curve]
        pk = np.maximum.accumulate(eq)
        return float(np.max(pk - eq)) if len(eq) > 1 else 0.0

    eq_curve = np.array([t["equity_after"] for t in trades])
    running_peak = np.maximum.accumulate(np.r_[5000.0, eq_curve])
    dd_usd = float(np.max(running_peak - np.r_[5000.0, eq_curve]))
    return {
        "n": len(trades),
        "wr": round(float(100 * (rs > 0).mean()), 2),
        "pf_r": round(float(gw_r / gl_r), 3) if gl_r > 0 else 99.9,
        "pf_usd": round(float(gw_u / gl_u), 3) if gl_u > 0 else 99.9,
        "exp_r": round(float(rs.mean()), 4),
        "sum_r": round(float(rs.sum()), 2),
        "net_usd": round(float(usd.sum()), 2),
        "maxdd_r": round(maxdd(rs), 2),
        "maxdd_usd": round(dd_usd, 2),
        "avg_hold_min": round(float(np.mean([t["hold_min"] for t in trades])), 1),
        "realized_rr": round(float(rs[rs > 0].mean() / -rs[rs <= 0].mean()), 3)
        if (rs > 0).any() and (rs <= 0).any() else 0.0,
    }
