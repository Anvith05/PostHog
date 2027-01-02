#!/usr/bin/env python3
"""
validation/trend_wf.py — TREND variant walk-forward (Phase 5, spec §2).

Nine PRE-REGISTERED variants (fixed before running; the session window
13:00-21:00 UTC and all structural choices were specified a priori, not
searched):
  base           TREND as-is (gate searched)
  session        + entry-hour filter 13-21 UTC
  gate45         regime-probability gate fixed at 0.45
  trail10/15     trailing stop 1.0/1.5 x ATR, activation 1.0/1.5R
  rr20 / rr30    target fixed at 2R / 3R
  sess_gate      session + gate45
  sess_trail15   session + trail1.5

Per quarter: parameters searched on expanding train ONLY (variant structure
fixed), evaluated on the next unseen quarter. Qualification (spec §1/§10):
WF-aggregate WR>=50%, realized RR>=2.0, PF>=1.5, sumR>0, n>=50, and
sumR>0 in >=5 of 8 quarters. 2026 quarters were previously inspected at
family level (Phases 3-4) — they are confirmatory within WF (selection
never sees them early) but NOT pristine; stated in the final report.
"""
import json

import numpy as np
import optuna

import engine as E
import families as Fam
import search as S
import walkforward as WF

optuna.logging.set_verbosity(optuna.logging.WARNING)

VARIANTS = {
    "base": {},
    "session": {"session": (13, 21)},
    "gate45": {"gate": 0.45},
    "trail10": {"trail": (1.0, 1.0)},
    "trail15": {"trail": (1.5, 1.5)},
    "rr20": {"rr": 2.0},
    "rr30": {"rr": 3.0},
    "sess_gate": {"session": (13, 21), "gate": 0.45},
    "sess_trail15": {"session": (13, 21), "trail": (1.5, 1.5)},
}


def apply_variant(p, sigs, feats, spec):
    atr_map = {int(c): float(a) for c, a in zip(feats["close_ts"], feats["atr"])}
    out = sigs
    if "session" in spec:
        h0, h1 = spec["session"]
        out = [s for s in out if h0 <= int((s["ts"] % 86400) // 3600) < h1]
    if "trail" in spec:
        dm, act = spec["trail"]
        new = []
        for s in out:
            s = dict(s)
            atr = atr_map.get(s["ts"], 0.0)
            if atr > 0:
                s["trail_dist"] = dm * atr
                s["trail_act_r"] = act
            new.append(s)
        out = new
    return out


def variant_signals(name, p, feats, drop_gate=False):
    spec = dict(VARIANTS[name])
    if drop_gate:
        spec.pop("gate", None)
    p2 = dict(p)
    if drop_gate:
        p2["gate"] = 0.0
    if "gate" in spec:
        p2["gate"] = spec["gate"]
    if "rr" in spec:
        p2["rr"] = spec["rr"]
    _, generate = Fam.FAMILIES["TREND"]
    return apply_variant(p2, generate(p2, feats), feats, spec)


def run_trend_wf(feats, m1, trials=40, max_steps=8, cfg=None, log=print):
    cfg = cfg or E.Cfg()
    suggest, _ = Fam.FAMILIES["TREND"]
    results = {}
    for vname in VARIANTS:
        oos, step_params, quarter_sums = [], [], []
        for qi, (qlab, qs, qe) in enumerate(WF.QUARTERS[:max_steps]):
            def objective(trial, _qs=qs, _v=vname):
                p = suggest(trial)
                try:
                    sigs = variant_signals(_v, p, feats)
                    trades, _ = E.run_backtest(m1, sigs, cfg)
                except Exception:
                    return -10.0
                return S.fitness(E.metrics([t for t in trades if t["entry_ts"] < _qs]))
            study = optuna.create_study(direction="maximize",
                                        sampler=optuna.samplers.TPESampler(seed=1000 + qi))
            study.optimize(objective, n_trials=trials, show_progress_bar=False)
            p = study.best_params
            step_params.append(p)
            sigs = variant_signals(vname, p, feats)
            trades, _ = E.run_backtest(m1, sigs, cfg)
            qoos = [t for t in trades if qs <= t["entry_ts"] < qe]
            oos += qoos
            quarter_sums.append(round(sum(t["pnl_r"] for t in qoos), 2))
        m = E.metrics(oos)
        qual = (m["wr"] >= 50 and m.get("realized_rr", 0) >= 2.0 and m["pf_r"] >= 1.5
                and m["sum_r"] > 0 and m["n"] >= 50
                and sum(1 for x in quarter_sums if x > 0) >= 5)
        results[vname] = {"metrics": m, "oos_trades": oos, "quarter_sum_r": quarter_sums,
                          "step_params": step_params,
                          "chosen_params": WF.chosen_params(step_params) if step_params else {},
                          "qualifies": bool(qual)}
        log(f"TREND-WF {vname:14} n={m['n']} WR={m['wr']}% PF={m['pf_r']} RR={m.get('realized_rr')} "
            f"sumR={m['sum_r']} quarters+={sum(1 for x in quarter_sums if x > 0)}/8 qualifies={qual}")
    return results
