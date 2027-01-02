#!/usr/bin/env python3
"""
validation/trend_variants.py — pre-registered structural variants for the
TREND family (spec: strengthen the weak edge WITHOUT more search).

The variants were fixed before seeing their results; parameters come from
walk-forward selection (train-side only). Each variant changes ONE structural
element vs base: target multiple, trailing stop, entry-session window chosen
on train only, stronger regime gate, or cost stress. Judged on valid+test.
"""
import copy

import numpy as np
import pandas as pd

import engine as E
import families as Fam
import search as S


def _atr_map(feats):
    return {int(c): float(a) for c, a in zip(feats["close_ts"], feats["atr"])}


def _with_trail(sigs, feats, dist_mult, act_r):
    amap = _atr_map(feats)
    out = []
    for s in sigs:
        s = dict(s)
        atr = amap.get(s["ts"], 0.0)
        if atr > 0:
            s["trail_dist"] = dist_mult * atr
            s["trail_act_r"] = act_r
        out.append(s)
    return out


def _best_window_hours(base_trades):
    """8h contiguous UTC window with best train PF (n>=20), train entries only."""
    tr = [t for t in base_trades if t["entry_ts"] < S.TRAIN_END]
    if len(tr) < 40:
        return None
    import collections
    by_hour = collections.defaultdict(list)
    for t in tr:
        by_hour[int((t["entry_ts"] % 86400) // 3600)].append(t["pnl_r"])
    best, best_pf = None, -1
    for h0 in range(24):
        rs = [r for h in range(h0, h0 + 8) for r in by_hour.get(h % 24, [])]
        if len(rs) < 20:
            continue
        gw = sum(r for r in rs if r > 0); gl = -sum(r for r in rs if r <= 0)
        pf = gw / gl if gl > 0 else 9.9
        if pf > best_pf:
            best_pf, best = pf, (h0 % 24, (h0 + 8) % 24)
    return best


def run_variants(feats, m1, base_params, cfg=None):
    cfg = cfg or E.Cfg()
    _, generate = Fam.FAMILIES["TREND"]
    results = {}

    def ev(name, p, transform=None, ecfg=None):
        sigs = generate(p, feats)
        if transform:
            sigs = transform(sigs)
        trades, _ = E.run_backtest(m1, sigs, ecfg or cfg)
        results[name] = S.split_metrics(trades)
        return trades

    base_trades = ev("V0_base", dict(base_params))
    p = dict(base_params); p["rr"] = 3.0
    ev("V1_rr3.0", p)
    p = dict(base_params); p["rr"] = min(2.0, base_params.get("rr", 2.0))
    ev("V2_rr2.0", p)
    ev("V3_trail1.0", dict(base_params), transform=lambda s: _with_trail(s, feats, 1.0, 1.0))
    ev("V4_trail1.5", dict(base_params), transform=lambda s: _with_trail(s, feats, 1.5, 1.5))
    win = _best_window_hours(base_trades)
    if win:
        h0, h1 = win
        def sess(sigs, h0=h0, h1=h1):
            def inside(h):
                return (h0 <= h < h1) if h0 < h1 else (h >= h0 or h < h1)
            return [s for s in sigs if inside(int((s["ts"] % 86400) // 3600))]
        ev(f"V5_session_{h0}_{h1}", dict(base_params), transform=sess)
    p = dict(base_params); p["gate"] = 0.5
    ev("V6_gate0.5", p)
    stress = E.Cfg(slippage=0.10, commission=cfg.commission, risk_pct=cfg.risk_pct,
                   base_equity=cfg.base_equity, max_per_day=cfg.max_per_day)
    ev("V7_coststress", dict(base_params), ecfg=stress)
    return results, win
