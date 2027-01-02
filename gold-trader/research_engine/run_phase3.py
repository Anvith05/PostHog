#!/usr/bin/env python3
"""
research_engine/run_phase3.py — Phase 3 orchestrator: backtester verification
+ four-family strategy discovery search.

Order of operations (verification BEFORE search, per spec honesty rules):
  1. Load verified M1 (download if cache cold).
  2. BT2 reference reproduction through the generic engine — the search is
     only trusted if the engine reproduces the known 132-trade/PF-1.50 result.
  3. Build 15m features + regime probabilities for all bars (HGB refit on
     train split, seed-fixed — same config as Phase 2).
  4. Optuna search per family on TRAIN entries only; top-5 per family then
     scored on VALID/TEST.
  5. Write optimization_results.csv, candidates.json, discovery_report.md.

Env: PHASE3_TRIALS (default 150), PHASE3_FAMILIES (comma list),
     PHASE3_PROC, PHASE3_SKIP_DOWNLOAD=1, PHASE3_VERIFY_STRICT=1 (CI).
Run: python3 gold-trader/research_engine/run_phase3.py
"""
import csv
import json
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "data_acquisition"))
sys.path.insert(0, os.path.join(HERE, "features"))
sys.path.insert(0, os.path.join(HERE, "regime_detection"))
sys.path.insert(0, os.path.join(HERE, "backtesting"))
sys.path.insert(0, os.path.join(HERE, "strategy_discovery"))
T0 = time.time()
OUT = os.path.join(HERE, "strategy_discovery")


def log(m):
    print(f"::notice::{m}", flush=True)


def regime_probs(feats):
    """HGB (Phase-2 config) fit on train split; probabilities for ALL bars."""
    import numpy as np
    import pandas as pd
    from sklearn.ensemble import HistGradientBoostingClassifier
    import labels as L
    import features as F

    labs, _, _ = L.make_labels(feats)
    cols = F.FEATURE_COLS
    usable = pd.notna(labs) & feats[cols].notna().all(axis=1).to_numpy()
    dt = pd.DatetimeIndex(feats["dt"])
    X = feats[cols].to_numpy(float)
    yv = np.asarray(labs, dtype=object)
    # train rows: usable, start before 2025-07-01, label window fully inside train (purge)
    cut = pd.Timestamp("2025-07-01", tz="UTC")
    tr_idx = np.flatnonzero(usable & (dt < cut))
    tr_idx = tr_idx[tr_idx < len(feats) - L.HORIZON]
    tr_idx = tr_idx[dt[tr_idx + L.HORIZON] < cut]
    balance = {c: int((yv[tr_idx] == c).sum()) for c in L.CLASSES}
    wmap = {c: len(tr_idx) / (4 * max(1, balance[c])) for c in L.CLASSES}
    sw = np.array([wmap[v] for v in yv[tr_idx]])
    clf = HistGradientBoostingClassifier(max_iter=400, learning_rate=0.06,
                                         max_leaf_nodes=31, min_samples_leaf=40,
                                         l2_regularization=1.0, random_state=42)
    clf.fit(X[tr_idx], yv[tr_idx], sample_weight=sw)
    ok = feats[cols].notna().all(axis=1).to_numpy()
    probs = np.full((len(feats), 4), 0.25)
    if ok.any():
        pp = clf.predict_proba(X[ok])
        for j, c in enumerate(clf.classes_):
            probs[ok, L.CLASSES.index(c)] = pp[:, j]
    for j, c in enumerate(L.CLASSES):
        feats[f"P_{c}"] = probs[:, j]
    log(f"regime probs ready (train bars {len(tr_idx)})")
    return feats


def main():
    proc = os.environ.get("PHASE3_PROC", os.path.join(HERE, "data", "processed"))
    have = os.path.isdir(proc) and len([f for f in os.listdir(proc) if f.endswith(".parquet")]) >= 100
    if not have and os.environ.get("PHASE3_SKIP_DOWNLOAD") != "1":
        import download_manager
        download_manager.run()
    import features as F
    import engine as E
    import bt2_reference as B2
    import search as S

    log("loading M1")
    m1df = F.load_all_m1(proc)                      # timestamp = epoch sec
    m1 = E.M1(m1df)
    log(f"M1 rows {len(m1df):,} ({time.time() - T0:.0f}s)")

    # ---- 1) BT2 verification anchor ----
    raw_minutes = m1df.copy()
    raw_minutes["timestamp"] = raw_minutes["timestamp"] // 60
    sigs = B2.generate_bt2_signals(raw_minutes, window=(1735689600, 1780272000))  # 2025-01-01..2026-06-01
    # original charged $0.45 spread + $0.06 commission total; engine limit fills
    # at the bid zone edge pay no entry spread, so 2*0.22 + 0.06 ≈ 0.50 ≈ original
    cfg_v = E.Cfg(slippage=0.22, commission=0.06, risk_pct=0.01, max_per_day=3)
    trades, _ = E.run_backtest(m1, sigs, cfg_v)
    mv = E.metrics(trades)
    exp = B2.EXPECTED
    log(f"BT2 VERIFY: n={mv['n']} (exp {exp['n']}) wr={mv['wr']} (exp {exp['wr']}) "
        f"pf_r={mv['pf_r']} pf_usd={mv['pf_usd']} (exp {exp['pf_r']}) sum_r={mv['sum_r']} (exp {exp['sum_r']})")
    print(f"::error::BT2VERIFY n={mv['n']} wr={mv['wr']} pf_r={mv['pf_r']} pf_usd={mv['pf_usd']} sum_r={mv['sum_r']}", flush=True)
    strict = os.environ.get("PHASE3_VERIFY_STRICT") == "1"
    # Tolerances set from the port's documented approximation classes (94%
    # trade identity, 1 flip at acceptance): dedupe liveness ignores
    # position/bias state, gate evaluated at touch minute vs candle start,
    # time-exit at 08:00 M1 close vs original 08:05 candle close.
    ok = abs(mv["n"] - exp["n"]) <= 4 and abs(mv["wr"] - exp["wr"]) <= 3.0 \
        and abs(mv["pf_usd"] - exp["pf_r"]) <= 0.25 and abs(mv["sum_r"] - exp["sum_r"]) <= 12.0
    log(f"BT2 verification {'PASS' if ok else 'MISMATCH — investigate before trusting search'}")
    trades_out = os.path.join(OUT, "bt2_verification_trades.csv.gz")
    import pandas as pd
    pd.DataFrame(trades).to_csv(trades_out, index=False, compression="gzip")
    # trade-by-trade diff vs the original study record (diagnostic channel)
    orig_path = os.path.join(HERE, "..", "research", "out", "asian", "ob_trades.json")
    if os.path.exists(orig_path):
        from datetime import datetime, timezone
        orig = json.load(open(orig_path))
        def ko(t):
            return (t["day"], t["side"], int(float(t["entry"]) + 0.5))
        def kn(t):
            d = datetime.fromtimestamp(int(t["entry_ts"]), timezone.utc).date().isoformat()
            return (d, t["side"], int(float(t["entry"]) + 0.5))
        O = {ko(t): t for t in orig}
        N = {kn(t): t for t in trades}
        lines = []
        for label, keys, srcd in (("ONLY_ORIG", [k for k in O if k not in N], O),
                                  ("ONLY_NEW", [k for k in N if k not in O], N)):
            for k in keys:
                t = srcd[k]
                lines.append(f"{label} {k} reason={t['reason']} pnl={t.get('pnl_usd')}")
        flips = 0
        for k in O:
            if k in N and (O[k]["pnl_usd"] > 0) != (N[k]["pnl_usd"] > 0):
                flips += 1
                lines.append(f"FLIP {k} orig={O[k]['reason']}/{O[k]['pnl_usd']} new={N[k]['reason']}/{N[k]['pnl_usd']}")
        summary = (f"only_orig={len([k for k in O if k not in N])} "
                   f"only_new={len([k for k in N if k not in O])} flips={flips}")
        print(f"::error::BT2DIFF summary {summary}", flush=True)
        with open(os.path.join(OUT, "bt2_diff.txt"), "w") as fh:
            fh.write(f"BT2DIFF {summary}\n" + "\n".join(lines) + "\n")
    if strict and not ok:
        print("::error::BT2 verification failed on real data — engine/signal mismatch", flush=True)
        return 1

    # ---- 2) features + regime probs ----
    feats = F.build_features(m1df)
    log(f"15m bars {len(feats):,} ({time.time() - T0:.0f}s)")
    feats = regime_probs(feats)

    # ---- 3) searches ----
    trials = int(os.environ.get("PHASE3_TRIALS", "150"))
    fams = [s.strip() for s in os.environ.get("PHASE3_FAMILIES", "TREND,RANGE,HIGH_VOL,LOW_VOL").split(",") if s.strip()]
    all_rows, all_cands = [], []
    for fam in fams:
        log(f"search {fam} ({trials} trials)")
        rows, cands = S.run_family(fam, feats, m1, trials=trials, seed=42, log=log)
        all_rows += rows
        all_cands += cands
        best = cands[0]["metrics"] if cands else {}
        if best:
            log(f"{fam} best(train-fit {cands[0]['fitness']:.2f}): "
                f"train n={best['train']['n']} pf={best['train']['pf_r']} wr={best['train']['wr']} | "
                f"valid pf={best['valid']['pf_r']} wr={best['valid']['wr']} n={best['valid']['n']} | "
                f"test pf={best['test']['pf_r']} wr={best['test']['wr']} n={best['test']['n']}")

    with open(os.path.join(OUT, "optimization_results.csv"), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(all_rows[0].keys()))
        w.writeheader(); w.writerows(all_rows)
    with open(os.path.join(OUT, "candidates.json"), "w") as fh:
        json.dump({"generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                   "bt2_verification": {"metrics": mv, "expected": exp, "pass": ok},
                   "candidates": all_cands}, fh, indent=1)

    md = ["# Strategy discovery — Phase 3 report", "",
          "## Engine verification (BT2 anchor)", "",
          f"- reproduced: n={mv['n']} WR={mv['wr']}% PF(R)={mv['pf_r']} sumR={mv['sum_r']} "
          f"(expected n=132 WR=40.9 PF=1.50 +56.1R) → **{'PASS' if ok else 'MISMATCH'}**",
          "- costs: real bid/ask fills, slippage $0.22/side for the check "
          "(≈ original $0.45 spread + $0.06 commission total), stop-first.",
          "", "## Best candidate per family (train-fit, then untouched splits)", ""]
    for fam in fams:
        c = [x for x in all_cands if x["family"] == fam]
        if not c:
            md.append(f"### {fam}: no candidates"); continue
        b = c[0]
        md += [f"### {fam}", "", f"params: `{json.dumps(b['params'])}`", "",
               "| split | n | WR% | PF(R) | expR | sumR | maxDD_R | realizedRR |",
               "|---|---|---|---|---|---|---|---|"]
        for sp in ("train", "valid", "test"):
            mm = b["metrics"][sp]
            md.append(f"| {sp} | {mm['n']} | {mm['wr']} | {mm['pf_r']} | {mm['exp_r']} | "
                      f"{mm['sum_r']} | {mm['maxdd_r']} | {mm.get('realized_rr', 0)} |")
        md.append("")
    md += ["## Acceptance targets (spec §10) — honest status", "",
           "WR ≥ 50% AND realized RR ≥ 2.0 AND PF ≥ 1.5, positive out-of-sample. "
           "See candidates.json for all splits; Phase 4 applies walk-forward, "
           "Monte-Carlo and sensitivity validation before any candidate is accepted."]
    with open(os.path.join(OUT, "discovery_report.md"), "w") as fh:
        fh.write("\n".join(md))
    log(f"phase3 done in {time.time() - T0:.0f}s · rows={len(all_rows)} candidates={len(all_cands)}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        for line in traceback.format_exc().splitlines()[-18:]:
            print(f"::error::{line}", flush=True)
        raise
