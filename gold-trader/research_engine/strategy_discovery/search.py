#!/usr/bin/env python3
"""
strategy_discovery/search.py

Optuna (TPE) parameter search per family on the TRAIN split only
(2024-01 -> 2025-06-30 entries). Validation (H2-2025) and test (2026)
splits are touched AFTER the search, per candidate, never during it.

Fitness (train): expectancy_R * sqrt(n) / (1 + 0.1 * maxDD_R), with a hard
pull toward >=60 trades. This rewards consistent per-trade edge sampled
often, penalizes drawdown-heavy curves, and cannot be gamed by a single
lucky month as easily as raw profit (which is reported, not optimized).
"""
import json
import math

import optuna

import engine as E
import families as Fam

TRAIN_END = 1751328000      # 2025-07-01 00:00 UTC
VALID_END = 1767225600      # 2026-01-01 00:00 UTC
optuna.logging.set_verbosity(optuna.logging.WARNING)


def fitness(m):
    n = m["n"]
    if n < 60:
        return -10.0 + n / 6.0
    return m["exp_r"] * math.sqrt(n) / (1.0 + 0.1 * m["maxdd_r"])


def split_metrics(trades):
    tr = [t for t in trades if t["entry_ts"] < TRAIN_END]
    va = [t for t in trades if TRAIN_END <= t["entry_ts"] < VALID_END]
    te = [t for t in trades if t["entry_ts"] >= VALID_END]
    return {"train": E.metrics(tr), "valid": E.metrics(va), "test": E.metrics(te)}


def run_family(name, feats, m1, trials=150, seed=42, cfg=None, log=print):
    cfg = cfg or E.Cfg()
    suggest, generate = Fam.FAMILIES[name]
    rows = []

    def objective(trial):
        p = suggest(trial)
        try:
            sigs = generate(p, feats)
            trades, _ = E.run_backtest(m1, sigs, cfg)
        except Exception as e:
            log(f"::warning::{name} trial {trial.number} errored ({type(e).__name__}: {e}) — scored -10", flush=True)
            rows.append({"family": name, "trial": trial.number, "params": json.dumps(p),
                         "fitness": -10.0, "train_n": 0, "train_wr": 0.0, "train_pf_r": 0.0,
                         "train_exp_r": 0.0, "train_sum_r": 0.0, "train_maxdd_r": 0.0,
                         "train_realized_rr": 0.0})
            return -10.0
        mtr = E.metrics([t for t in trades if t["entry_ts"] < TRAIN_END])
        fit = fitness(mtr)
        rows.append({"family": name, "trial": trial.number, "params": json.dumps(p),
                     "fitness": round(fit, 4),
                     **{f"train_{k}": mtr[k] for k in ("n", "wr", "pf_r", "exp_r", "sum_r", "maxdd_r", "realized_rr")}})
        if (trial.number + 1) % 25 == 0:
            log(f"::notice::{name} trial {trial.number + 1}/{trials} · best fitness so far "
                f"{max(r['fitness'] for r in rows):.2f}", flush=True)
        return fit

    study = optuna.create_study(direction="maximize",
                                sampler=optuna.samplers.TPESampler(seed=seed))
    study.optimize(objective, n_trials=trials, show_progress_bar=False)
    rows.sort(key=lambda r: -r["fitness"])
    candidates = []
    for r in rows[:5]:
        p = json.loads(r["params"])
        sigs = generate(p, feats)
        trades, _ = E.run_backtest(m1, sigs, cfg)
        candidates.append({"family": name, "fitness": r["fitness"], "params": p,
                           "metrics": split_metrics(trades)})
    return rows, candidates
