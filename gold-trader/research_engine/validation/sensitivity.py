#!/usr/bin/env python3
"""
validation/sensitivity.py — parameter sensitivity around a base candidate.

Each numeric parameter is perturbed by x0.70 / x0.85 / x1.15 / x1.30 (clipped
to sane bounds); categoricals are flipped to their alternatives. A candidate
on a broad plateau (all perturbations still profitable OOS) is trusted; a
spike (only the exact point works) is rejected. The "plateau score" is the
share of perturbations with valid+test PF > 1.0.
"""
import numpy as np

import engine as E
import families as Fam
import search as S

FACTORS = [0.70, 0.85, 1.15, 1.30]
CLIP = {"rr": (1.2, 4.0), "gate": (0.0, 0.95), "h0": (0, 23), "h1": (1, 24),
        "rsi_lo": (5, 60), "rsi_hi": (40, 95), "rsi_ext": (5, 48)}


def _clip(k, v):
    lo, hi = CLIP.get(k, (None, None))
    if lo is not None:
        v = max(lo, min(hi, v))
    return v


def sensitivity(fam, base_params, feats, m1, cfg=None, cats=None):
    cfg = cfg or E.Cfg()
    _, generate = Fam.FAMILIES[fam]
    rows = []

    DEFAULTS = {"margin_atr": 0.3, "rsi_ext": 32.0, "confirm": 0, "n_sweep": 20,
                "n_break": 20, "mom_min": 0.0, "touch_band": 0.2,
                "rsi_lo": 35.0, "rsi_hi": 60.0}

    def ev(p, tag):
        p = {**DEFAULTS, **p}      # mode-flip perturbations need sibling defaults
        sigs = generate(p, feats)
        trades, _ = E.run_backtest(m1, sigs, cfg)
        sm = S.split_metrics(trades)
        rows.append({"family": fam, "perturbation": tag,
                     **{f"{sp}_{k}": sm[sp][k] for sp in ("valid", "test")
                        for k in ("n", "pf_r", "wr", "sum_r")}})
        return sm

    ev(dict(base_params), "base")
    for k, v in base_params.items():
        if k in ("mode", "tgt_mode", "stop_mode", "confirm"):
            for alt in (cats or {}).get(k, []):
                if alt != v:
                    p = dict(base_params); p[k] = alt
                    ev(p, f"{k}={alt}")
        elif isinstance(v, (int, float)):
            for fct in FACTORS:
                nv = _clip(k, v * fct)
                if k in ("h0", "h1", "n_break", "n_sweep"):
                    nv = int(round(nv))
                p = dict(base_params); p[k] = nv
                if p.get("h1", 24) <= p.get("h0", 0):
                    continue
                ev(p, f"{k}x{fct}={nv}")
    ok = sum(1 for r in rows if r["perturbation"] != "base"
             and r["valid_pf_r"] > 1.0 and r["test_pf_r"] > 1.0)
    tot = max(1, len(rows) - 1)
    return rows, round(ok / tot, 3)
