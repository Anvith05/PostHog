#!/usr/bin/env python3
"""
validation/walkforward.py — expanding-window walk-forward optimization.

For each test quarter (2025Q1..2026Q4): search parameters on ALL data before
the quarter (expanding train), then evaluate ONLY on that quarter. The
concatenated quarterly predictions are genuinely out-of-sample — this is
the selection method that replaces best-of-150-on-train (winner's curse).

Chosen finalist parameters per family = per-parameter median across the
8 step-winners (majority vote for mode-like ints) — a stability choice,
not the single best historical fit.
"""
import json
from collections import Counter

import numpy as np
import optuna

import engine as E
import families as Fam
import search as S

optuna.logging.set_verbosity(optuna.logging.WARNING)

QUARTERS = [("2025Q1", 1735689600, 1743465600), ("2025Q2", 1743465600, 1751328000),
            ("2025Q3", 1751328000, 1759276800), ("2025Q4", 1759276800, 1767225600),
            ("2026Q1", 1767225600, 1775001600), ("2026Q2", 1775001600, 1782864000),
            ("2026Q3", 1782864000, 1790812800), ("2026Q4", 1790812800, 1798761600)]
INT_KEYS = {"mode", "tgt_mode", "stop_mode", "confirm", "h0", "h1", "n_break", "n_sweep"}


def _best_on_train(suggest, generate, feats, m1, cfg, train_end, trials, seed):
    def objective(trial):
        p = suggest(trial)
        try:
            sigs = generate(p, feats)
            trades, _ = E.run_backtest(m1, sigs, cfg)
        except Exception:
            return -10.0
        m = E.metrics([t for t in trades if t["entry_ts"] < train_end])
        return S.fitness(m)
    study = optuna.create_study(direction="maximize",
                                sampler=optuna.samplers.TPESampler(seed=seed))
    study.optimize(objective, n_trials=trials, show_progress_bar=False)
    return study.best_params, float(study.best_value)


def chosen_params(step_params):
    keys = set()
    for p in step_params:
        keys.update(p.keys())
    out = {}
    for k in keys:
        vals = [p[k] for p in step_params if k in p]
        if not vals:
            continue
        if k in INT_KEYS or k == "mode":
            out[k] = int(Counter(vals).most_common(1)[0][0])
        else:
            out[k] = float(np.median(vals))
    # mode-dependent keys: fill sane defaults so generate() never KeyErrors
    out.setdefault("n_break", 20)
    out.setdefault("mom_min", 0.0)
    out.setdefault("touch_band", 0.2)
    if out.get("mode", 0) == 1:
        out.setdefault("rsi_lo", 35.0)
        out.setdefault("rsi_hi", 60.0)
    else:
        out.setdefault("rsi_lo", 0.0)
    if out.get("h1", 0) <= out.get("h0", 0):
        out["h1"] = min(24, out.get("h0", 0) + 8)
    return out


def run_wf(feats, m1, families, trials=60, max_steps=8, cfg=None, log=print):
    cfg = cfg or E.Cfg()
    steps, oos_by_family, chosen = [], {}, {}
    for fam in families:
        suggest, generate = Fam.FAMILIES[fam]
        fam_oos, fam_params = [], []
        for qi, (qlab, qs, qe) in enumerate(QUARTERS[:max_steps]):
            p, fit = _best_on_train(suggest, generate, feats, m1, cfg, qs, trials, 42 + qi)
            fam_params.append(p)
            sigs = generate(p, feats)
            trades, _ = E.run_backtest(m1, sigs, cfg)
            oos = [t for t in trades if qs <= t["entry_ts"] < qe]
            fam_oos += oos
            tm = E.metrics([t for t in trades if t["entry_ts"] < qs])
            om = E.metrics(oos)
            steps.append({"family": fam, "quarter": qlab, "train_fitness": round(fit, 4),
                          "params": json.dumps(p),
                          "train_n": tm["n"], "train_pf_r": tm["pf_r"], "train_wr": tm["wr"],
                          "oos_n": om["n"], "oos_pf_r": om["pf_r"], "oos_wr": om["wr"],
                          "oos_exp_r": om["exp_r"], "oos_sum_r": om["sum_r"]})
            log(f"WF {fam} {qlab}: train PF {tm['pf_r']} (n={tm['n']}) -> OOS PF {om['pf_r']} "
                f"WR {om['wr']}% (n={om['n']})")
        oos_by_family[fam] = fam_oos
        chosen[fam] = chosen_params(fam_params) if fam_params else {}
    return steps, oos_by_family, chosen
