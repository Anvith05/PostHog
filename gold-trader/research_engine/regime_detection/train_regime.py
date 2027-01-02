#!/usr/bin/env python3
"""
research_engine/regime_detection/train_regime.py

Regime classification (spec §2/§9): predict the forward-4h regime class
(TREND / RANGE / HIGH_VOL / LOW_VOL) from causal 15m features.

Models compared on the untouched 2026 test split:
  1. RULE   — nowcast thresholds on current ADX / ATR-percentile (the kind of
              logic a human would hand-code). This is the baseline to beat.
  2. HGB    — sklearn HistGradientBoosting (gradient-boosted trees).
Deep sequence models (GRU/LSTM/TCN) are evaluated in the Phase-3 predictive
stage where the target (P(reach 2R before SL)) is directly economic; here a
sequence model would only be justified if it beats HGB out-of-sample, and
the honest cheap test comes first (spec: "deep learning must add genuine
value — do not add neural networks for appearance").

Outputs: regime_metrics.json, regime_report.md, regime_predictions.csv.gz
(test-split predictions with probabilities — Phase 3 consumes these).
"""
import json
import os
from datetime import datetime, timezone

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix

import labels as L
import features as F

HERE = os.path.dirname(os.path.abspath(__file__))
CLASSES = L.CLASSES


def rule_predict(df):
    out = np.full(len(df), "RANGE", dtype=object)
    adx = df["adx"].to_numpy(); ap = df["atr_pct"].to_numpy()
    out[(ap >= 0.70)] = "HIGH_VOL"
    out[(ap <= 0.30) & (ap >= 0)] = "LOW_VOL"
    out[(ap > 0.30) & (ap < 0.70) & (adx >= 25)] = "TREND"
    return out


def run(feats):
    cols = F.FEATURE_COLS
    labs, er, frv = L.make_labels(feats)
    feats = feats.copy()
    feats["label"] = labs
    feats["fwd_er"] = er
    feats["fwd_rv"] = frv
    ok_mask = feats["label"].notna() & feats[cols].notna().all(axis=1)
    data = feats[ok_mask].reset_index(drop=True)
    X = data[cols].to_numpy(float)
    y = data["label"].to_numpy()
    # positions in filtered frame via time cutoffs (frame preserves time order)
    dt = pd.DatetimeIndex(data["dt"])
    def pos_range(start, end, purge_end=False):
        s = dt.searchsorted(pd.Timestamp(start, tz="UTC"))
        e = dt.searchsorted(pd.Timestamp(end, tz="UTC")) - (L.HORIZON if purge_end else 0)
        return np.arange(s, max(s, e))
    tr = pos_range("1900-01-01", "2025-07-01", purge_end=True)
    va = pos_range("2025-07-01", "2026-01-01", purge_end=True)
    te = pos_range("2026-01-01", "2999-01-01")
    te = te[te < len(data) - L.HORIZON]

    balance = {c: int((y == c).sum()) for c in CLASSES}
    wmap = {c: len(y) / (4 * max(1, balance[c])) for c in CLASSES}
    sw = np.array([wmap[v] for v in y])

    clf = HistGradientBoostingClassifier(
        max_iter=400, learning_rate=0.06, max_leaf_nodes=31,
        min_samples_leaf=40, l2_regularization=1.0, random_state=42)
    clf.fit(X[tr], y[tr], sample_weight=sw[tr])
    proba = clf.predict_proba(X[te])
    classes_fit = list(clf.classes_)
    pred = np.array([classes_fit[i] for i in proba.argmax(axis=1)])
    proba_full = pd.DataFrame(0.0, index=range(len(te)), columns=CLASSES)
    for j, c in enumerate(classes_fit):
        proba_full[c] = proba[:, j]
    pred = proba_full.columns.to_numpy()[proba_full.to_numpy().argmax(axis=1)]

    rule_pred = rule_predict(data.iloc[te])
    metrics = {
        "generated": datetime.now(timezone.utc).isoformat(),
        "label_horizon": f"{L.HORIZON} x 15m bars (4h), ER threshold {L.ER_TREND}",
        "splits": {"train": [str(dt[tr[0]].date()), str(dt[tr[-1]].date()), len(tr)],
                   "valid": [str(dt[va[0]].date()), str(dt[va[-1]].date()), len(va)],
                   "test": [str(dt[te[0]].date()), str(dt[te[-1]].date()), len(te)]},
        "class_balance_all": balance,
        "hgb_test_accuracy": round(float(accuracy_score(y[te], pred)), 4),
        "rule_test_accuracy": round(float(accuracy_score(y[te], rule_pred)), 4),
        "hgb_report": classification_report(y[te], pred, labels=CLASSES, zero_division=0),
        "rule_report": classification_report(y[te], rule_pred, labels=CLASSES, zero_division=0),
        "hgb_confusion": confusion_matrix(y[te], pred, labels=CLASSES).tolist(),
        "rule_confusion": confusion_matrix(y[te], rule_pred, labels=CLASSES).tolist(),
        "confusion_classes": CLASSES,
        "notes": [
            "Labels use the forward 4h window; splits purge 16 bars across boundaries.",
            "Features are causal at bar close. Test split (2026) untouched during fitting.",
            "Deep sequence models deferred to Phase-3 predictive targets (P(2R before SL)) "
            "where the economic target justifies them; trees are the honest first test.",
        ],
    }
    # permutation importance on a test subsample (bounded cost)
    rng = np.random.default_rng(42)
    sub = rng.choice(te, size=min(4000, len(te)), replace=False)
    pi = permutation_importance(clf, X[sub], y[sub], n_repeats=3, random_state=42)
    imp = sorted(zip(cols, pi.importances_mean), key=lambda kv: -kv[1])
    metrics["permutation_importance_top"] = [(c, round(float(v), 4)) for c, v in imp[:12]]

    with open(os.path.join(HERE, "regime_metrics.json"), "w") as f:
        json.dump(metrics, f, indent=1)

    preds = pd.DataFrame({
        "dt": data["dt"].iloc[te].values, "true": y[te], "pred": pred,
        "rule_pred": rule_pred,
        **{f"p_{c}": proba_full[c].to_numpy() for c in CLASSES},
    })
    preds.to_csv(os.path.join(HERE, "regime_predictions.csv.gz"), index=False)

    md = ["# Regime detection results (Phase 2)", "",
          f"Labels: forward-4h regime (vol axis vs trailing quantiles; ER≥{L.ER_TREND} trend axis). "
          f"Splits purged by {L.HORIZON} bars. Features causal at 15m close.", "",
          f"| model | 2026 test accuracy |", "|---|---|",
          f"| rule baseline (ADX/ATR thresholds) | {metrics['rule_test_accuracy']} |",
          f"| HistGradientBoosting (30 features) | **{metrics['hgb_test_accuracy']}** |", "",
          f"Class balance (all usable bars): {balance}", "",
          "## HGB per-class (test)", "", metrics["hgb_report"], "",
          "## Rule baseline per-class (test)", "", metrics["rule_report"], "",
          "## Confusion matrix — HGB (rows=true, cols=pred; order " +
          ", ".join(CLASSES) + ")", ""]
    md += ["| true\\pred | " + " | ".join(CLASSES) + " |",
           "|" + "---|" * (len(CLASSES) + 1)]
    for i, c in enumerate(CLASSES):
        md.append(f"| {c} | " + " | ".join(str(v) for v in metrics["hgb_confusion"][i]) + " |")
    md += ["", "## Top permutation importances (test subsample)", ""]
    md += [f"- {c}: {v}" for c, v in metrics["permutation_importance_top"][:10]]
    md += ["", "## Notes", ""] + [f"- {n}" for n in metrics["notes"]]
    with open(os.path.join(HERE, "regime_report.md"), "w") as f:
        f.write("\n".join(md))
    print(f"::notice::regime test accuracy: HGB {metrics['hgb_test_accuracy']} vs rule {metrics['rule_test_accuracy']}", flush=True)
    print(f"::notice::class balance: {balance}", flush=True)
    return metrics
