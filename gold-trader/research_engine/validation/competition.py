#!/usr/bin/env python3
"""
validation/competition.py — global competition engine (spec §4/§15B).

Chronological replay from scratch (NOT a merge of finished trade lists):
signals from all families are generated with the parameters that were
knowable at each quarter (walk-forward step params), scored causally at
decision time, and executed through the same event engine used everywhere
else. Rules:
  - at most ONE executed trade per GMT day (day = fill_from // 86400, UTC)
  - at each fill moment, among signals decided by then with that fill time,
    the highest score wins; a position must be flat (no overlap)
  - score uses only past data: trailing walk-forward expectancy of the
    family (OOS trades already exited), current regime probability, and
    a setup-strength feature from the decision bar
        score = 2.0*trailing_expR + 1.0*P_family_regime + 0.5*setup_strength
    (weights fixed a priori, documented here — not fitted)
  - every candidate signal is logged with its disposition
    (executed / rejected_position_busy / rejected_daily_limit /
     rejected_lower_score / rejected_no_fill)
Executions go through engine.run_backtest on the selected set, so the
integrated result reconciles exactly with the event engine.
"""
import bisect
from collections import defaultdict

import numpy as np
import pandas as pd

import engine as E

SETUP = {
    "TREND": lambda r: min(abs(r["gap_ema20_50_atr"]), 2.0) / 2.0,
    "RANGE": lambda r: min(abs(r["close_vs_ema20_atr"]), 3.0) / 3.0,
    "HIGH_VOL": lambda r: r["atr_pct"],
    "LOW_VOL": lambda r: 1.0 - r["bbw_pct"],
}


class Scorer:
    def __init__(self, feats, oos_trades_by_family):
        self.rows = {int(c): i for i, c in enumerate(feats["close_ts"])}
        self.feats = feats.reset_index(drop=True)
        self.hist = {}
        for fam, trades in oos_trades_by_family.items():
            h = sorted((t["exit_ts"], t["pnl_r"]) for t in trades)
            self.hist[fam] = ([x[0] for x in h], [x[1] for x in h])

    def trailing_exp(self, fam, ts):
        if fam not in self.hist:
            return 0.0
        exits, pnls = self.hist[fam]
        j = bisect.bisect_left(exits, ts)
        if j < 10:
            return 0.0
        return float(np.mean(pnls[max(0, j - 100):j]))

    def score(self, fam, sig):
        i = self.rows.get(int(sig["ts"]))
        if i is None:
            return 0.0, {}
        r = self.feats.iloc[i]
        pcol = f"P_{fam}"
        preg = float(r[pcol]) if pcol in self.feats else 0.25
        strength = float(SETUP[fam](r)) if fam in SETUP else 0.0
        texp = self.trailing_exp(fam, int(sig["ts"]))
        comps = {"trailing_expR": round(texp, 4), "regime_prob": round(preg, 4),
                 "setup_strength": round(strength, 4)}
        return 2.0 * texp + 1.0 * preg + 0.5 * strength, comps


def select_and_replay(m1, signals, cfg=None):
    """signals: list of dicts with family/score attached.
    Returns (executed_trades, log_rows, selected_signals).
    Equity compounds through the selection loop itself, so the executed
    trade list is exactly what engine.run_backtest produced trade-by-trade.
    """
    cfg = cfg or E.Cfg()
    by_fill = defaultdict(list)
    for s in signals:
        by_fill[int(s["fill_from"])].append(s)
    free_time = -1
    used_days = set()
    equity = cfg.base_equity
    selected, trades = [], []
    disposition = {}
    trade_by_sig = {}
    for t in sorted(by_fill):
        group = by_fill[t]
        day = t // 86400
        if t < free_time:
            for s in group:
                disposition[id(s)] = "rejected_position_busy"
            continue
        if day in used_days:
            for s in group:
                disposition[id(s)] = "rejected_daily_limit"
            continue
        pick = max(group, key=lambda s: s.get("_score", 0.0))
        for s in group:
            disposition[id(s)] = "EXECUTED" if s is pick else "rejected_lower_score"
        cfg_i = E.Cfg(slippage=cfg.slippage, commission=cfg.commission,
                      risk_pct=cfg.risk_pct, base_equity=equity)
        trades1, _ = E.run_backtest(m1, [pick], cfg_i)
        if not trades1:
            disposition[id(pick)] = "rejected_no_fill"
            continue
        tr = trades1[0]
        selected.append(pick)
        trades.append(tr)
        trade_by_sig[id(pick)] = tr
        equity = tr["equity_after"]
        free_time = tr["exit_ts"]
        used_days.add(day)
    log_rows = []
    for s in signals:
        row = {"family": s.get("meta", {}).get("family", "?"), "signal_ts": int(s["ts"]),
               "fill_from": int(s["fill_from"]), "side": "BUY" if s["side"] > 0 else "SELL",
               "score": round(float(s.get("_score", 0.0)), 4),
               "disposition": disposition.get(id(s), "?")}
        row.update({f"score_{k}": v for k, v in (s.get("_score_comps") or {}).items()})
        tr = trade_by_sig.get(id(s))
        if tr:
            row.update({"entry_ts": tr["entry_ts"], "exit_ts": tr["exit_ts"],
                        "entry": tr["entry"], "exit_px": tr["exit_px"], "reason": tr["reason"],
                        "pnl_r": tr["pnl_r"], "pnl_usd": tr["pnl_usd"]})
        log_rows.append(row)
    return trades, log_rows, selected
