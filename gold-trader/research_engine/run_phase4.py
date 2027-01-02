#!/usr/bin/env python3
"""
research_engine/run_phase4.py — Phase 4 validation orchestrator.

  1. Walk-forward optimization (expanding train, 3-month steps) per family
  2. Parameter sensitivity around Phase-3 best candidates (plateau test)
  3. Monte Carlo (IID + monthly-block bootstrap) on WF out-of-sample trades
  4. Monthly / session / weekday / hourly analysis on WF OOS trades
  5. Regime-gate variants (train-chosen gate judged on valid/test)
  6. Pre-registered TREND structural variants
  7. finalists.json (WF-median parameters) + validation_report.md

Env: PHASE4_TRIALS (default 60), PHASE4_MAX_STEPS (default 8),
     PHASE4_PROC, PHASE4_SKIP_DOWNLOAD=1.
Run: python3 gold-trader/research_engine/run_phase4.py
"""
import csv
import json
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
for sub in ("data_acquisition", "features", "regime_detection", "backtesting",
            "strategy_discovery", "validation"):
    sys.path.insert(0, os.path.join(HERE, sub))
T0 = time.time()
OUT = os.path.join(HERE, "validation")


def log(m):
    print(f"::notice::{m}", flush=True)


def err_lines(e):
    for line in traceback.format_exc().splitlines()[-14:]:
        print(f"::error::{line}", flush=True)


def write_csv(name, rows):
    if not rows:
        return
    fields = []
    for r in rows:
        for k in r.keys():
            if k not in fields:
                fields.append(k)
    norm = [{k: r.get(k, "") for k in fields} for r in rows]
    with open(os.path.join(OUT, name), "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader(); w.writerows(norm)


def main():
    proc = os.environ.get("PHASE4_PROC", os.path.join(HERE, "data", "processed"))
    have = os.path.isdir(proc) and len([f for f in os.listdir(proc) if f.endswith(".parquet")]) >= 100
    if not have and os.environ.get("PHASE4_SKIP_DOWNLOAD") != "1":
        import download_manager
        download_manager.run()
    import features as F
    import engine as E
    import families as Fam
    import search as S
    import run_phase3 as R3
    import walkforward as WF
    import sensitivity as SENS
    import montecarlo as MC
    import analysis as AN
    import trend_variants as TV
    import pandas as pd

    trials = int(os.environ.get("PHASE4_TRIALS", "60"))
    max_steps = int(os.environ.get("PHASE4_MAX_STEPS", "8"))
    fams = ["TREND", "RANGE", "HIGH_VOL", "LOW_VOL"]

    log("loading M1 + features")
    m1df = F.load_all_m1(proc)
    m1 = E.M1(m1df)
    feats = R3.regime_probs(F.build_features(m1df))
    log(f"ready: M1 {len(m1df):,} rows · 15m bars {len(feats):,} ({time.time() - T0:.0f}s)")

    phase3_best = {}
    cand_path = os.path.join(HERE, "strategy_discovery", "candidates.json")
    if os.path.exists(cand_path):
        cj = json.load(open(cand_path))
        for c in cj["candidates"]:
            if c["family"] not in phase3_best:
                phase3_best[c["family"]] = c

    report = ["# Validation report — Phase 4", "",
              "Walk-forward (expanding train, 3-month steps) is the selection method; "
              "all headline metrics below are OUT-OF-SAMPLE. Phase-3 train-fits are "
              "shown only where labelled in-sample.", ""]
    finalists = {}

    # ---- 1) walk-forward ----
    log(f"walk-forward: {max_steps} steps x {trials} trials x {len(fams)} families")
    steps, oos_by_family, chosen = WF.run_wf(feats, m1, fams, trials=trials,
                                             max_steps=max_steps, log=log)
    write_csv("walkforward_steps.csv", steps)
    wf_rows = []
    for fam, trades in oos_by_family.items():
        for t in trades:
            wf_rows.append({"family": fam, **{k: t[k] for k in
                                ("entry_ts", "exit_ts", "side", "entry", "stop", "target",
                                 "exit_px", "reason", "pnl_r", "pnl_usd", "hold_min")}})
    if wf_rows:
        pd.DataFrame(wf_rows).to_csv(os.path.join(OUT, "wf_oos_trades.csv.gz"),
                                     index=False, compression="gzip")
    report += ["## 1. Walk-forward out-of-sample performance", "",
               "| family | OOS trades | WR% | PF(R) | expR | sumR | maxDD_R |", "|---|---|---|---|---|---|---|"]
    for fam in fams:
        m = E.metrics(oos_by_family.get(fam, []))
        print(f"::error::WF {fam}: n={m['n']} wr={m['wr']} pf_r={m['pf_r']} sum_r={m['sum_r']} exp_r={m['exp_r']}", flush=True)
        report.append(f"| {fam} | {m['n']} | {m['wr']} | {m['pf_r']} | {m['exp_r']} | {m['sum_r']} | {m['maxdd_r']} |")
        finalists[fam] = {"wf_params": chosen.get(fam, {}),
                          "wf_oos_metrics": m,
                          "phase3_best_params": phase3_best.get(fam, {}).get("params", {}),
                          "phase3_best_metrics": phase3_best.get(fam, {}).get("metrics", {})}
    report.append("")

    # ---- 2) sensitivity ----
    log("parameter sensitivity (Phase-3 best candidates)")
    sens_rows, plateau = [], {}
    cats = {"mode": [0, 1], "tgt_mode": [0, 1], "stop_mode": [0, 1], "confirm": [0, 1]}
    for fam in fams:
        base = phase3_best.get(fam, {}).get("params")
        if not base:
            continue
        try:
            rows, score = SENS.sensitivity(fam, base, feats, m1, cats=cats)
            sens_rows += rows; plateau[fam] = score
            log(f"sensitivity {fam}: plateau score {score}")
        except Exception:
            err_lines(None)
    write_csv("sensitivity_results.csv", sens_rows)
    report += ["## 2. Parameter sensitivity (plateau = share of perturbations with valid+test PF>1)", ""]
    report += [f"- {fam}: plateau {plateau.get(fam)} ({len([r for r in sens_rows if r['family']==fam])} perturbations)" for fam in fams]
    report.append("")

    # ---- 3) Monte Carlo ----
    log("Monte Carlo on WF OOS trades")
    mc_all = {}
    for fam in fams:
        try:
            mc_all[fam] = MC.mc_report(oos_by_family.get(fam, []))
        except Exception:
            err_lines(None)
    with open(os.path.join(OUT, "montecarlo.json"), "w") as fh:
        json.dump(mc_all, fh, indent=1)
    report += ["## 3. Monte Carlo (10k sims; monthly-block is the honest interval)", ""]
    for fam in fams:
        mc = mc_all.get(fam, {})
        mb = mc.get("monthly_blocks", {})
        iid = mc.get("iid", {})
        report.append(f"- {fam}: P(totalR>0) iid={iid.get('p_total_positive')} blocks={mb.get('p_total_positive')} "
                      f"| block totalR p05/p50/p95 = {mb.get('totalR_p05')}/{mb.get('totalR_median')}/{mb.get('totalR_p95')} "
                      f"| block maxDD_R p95 = {mb.get('maxddR_p95')}")
    report.append("")

    # ---- 4) monthly / session / weekday / hourly ----
    log("monthly/session/weekday/hourly analysis (WF OOS)")
    frames = [AN.with_dt(oos_by_family.get(f, []), f) for f in fams]
    all_df = pd.concat([f for f in frames if not f.empty], ignore_index=True) \
        if any(not f.empty for f in frames) else pd.DataFrame()
    if not all_df.empty:
        monthly, cal = AN.monthly_tables(all_df)
        write_csv("monthly_analysis.csv", monthly.to_dict("records") + cal.to_dict("records"))
        write_csv("session_analysis.csv", AN.session_table(all_df).to_dict("records"))
        wd, hr = AN.weekday_hourly_tables(all_df)
        write_csv("weekday_hourly.csv", wd.to_dict("records") + hr.to_dict("records"))
        write_csv("yearly_performance.csv", AN.yearly_table(all_df).to_dict("records"))
        report += ["## 4. Monthly / session / weekday (WF OOS)", "",
                   "Calendar-month disable flags need ≥12 trades over ≥2 years (see monthly_analysis.csv).",
                   "", "### Calendar-month flags", ""]
        if not cal.empty:
            flagged = cal[cal.flag == "DISABLE_REVIEW"]
            report.append(f"- flagged DISABLE-REVIEW: {len(flagged)} month-strategy cells"
                          + (": " + ", ".join(f"{r.family} M{int(r.cal_month)}" for r in flagged.itertuples()) if len(flagged) else ""))
            best = cal.sort_values("sum_r", ascending=False).head(5)
            report.append("- best calendar months by sumR: " +
                          ", ".join(f"{r.family} M{int(r.cal_month)} ({r.sum_r}R,n={r.n})" for r in best.itertuples()))
            worst = cal.sort_values("sum_r").head(5)
            report.append("- worst calendar months by sumR: " +
                          ", ".join(f"{r.family} M{int(r.cal_month)} ({r.sum_r}R,n={r.n})" for r in worst.itertuples()))
        report.append("")
    else:
        report += ["## 4. Monthly/session analysis: no OOS trades", ""]

    # ---- 5) regime gate variants ----
    log("regime-gate variants (WF-chosen params; gate selected on train)")
    gate_rows = []
    adx_map = {int(c): float(a) for c, a in zip(feats["close_ts"], feats["adx"])}
    for fam in fams:
        base = dict(chosen.get(fam, {}))
        if not base:
            continue
        _, generate = Fam.FAMILIES[fam]
        for theta in (0.0, 0.3, 0.45, 0.6):
            p = dict(base); p["gate"] = theta
            trades, _ = E.run_backtest(m1, generate(p, feats), E.Cfg())
            sm = S.split_metrics(trades)
            gate_rows.append({"family": fam, "variant": f"gate={theta}",
                              **{f"{sp}_{k}": sm[sp][k] for sp in ("train", "valid", "test")
                                 for k in ("n", "pf_r", "wr", "sum_r")}})
        if fam == "RANGE":  # rule veto: no fading when ADX is extreme (trend day)
            sigs = [s for s in generate(dict(base, gate=0.0), feats)
                    if adx_map.get(s["ts"], 0) < 30]
            trades, _ = E.run_backtest(m1, sigs, E.Cfg())
            sm = S.split_metrics(trades)
            gate_rows.append({"family": fam, "variant": "rule_adx<30_veto",
                              **{f"{sp}_{k}": sm[sp][k] for sp in ("train", "valid", "test")
                                 for k in ("n", "pf_r", "wr", "sum_r")}})
    write_csv("regime_gate_results.csv", gate_rows)
    report += ["## 5. Regime-gate variants (full table in regime_gate_results.csv)", ""]
    for fam in fams:
        fr = [r for r in gate_rows if r["family"] == fam]
        if not fr:
            continue
        tr_best = max(fr, key=lambda r: (r["train_pf_r"] if r["train_n"] >= 30 else -1))
        base_row = [r for r in fr if r["variant"] == "gate=0.0"][0]
        report.append(f"- {fam}: train-chosen gate `{tr_best['variant']}` → valid PF {tr_best['valid_pf_r']} "
                      f"(vs no-gate {base_row['valid_pf_r']}), test PF {tr_best['test_pf_r']} (vs {base_row['test_pf_r']})")
    report.append("")

    # ---- 6) TREND variants ----
    log("TREND pre-registered variants")
    try:
        tvar, win = TV.run_variants(feats, m1, chosen.get("TREND", {}))
        vrows = []
        for name, sm in tvar.items():
            vrows.append({"variant": name,
                          **{f"{sp}_{k}": sm[sp][k] for sp in ("train", "valid", "test")
                             for k in ("n", "pf_r", "wr", "exp_r", "sum_r", "realized_rr")}})
        write_csv("trend_variant_results.csv", vrows)
        report += ["## 6. TREND structural variants (pre-registered; params from WF)", "",
                   "| variant | train PF | valid PF | test PF | test WR | test sumR |", "|---|---|---|---|---|---|"]
        for r in vrows:
            report.append(f"| {r['variant']} | {r['train_pf_r']} | {r['valid_pf_r']} | {r['test_pf_r']} | {r['test_wr']} | {r['test_sum_r']} |")
        report.append(f"\nTrain-best 8h session window: {win}")
    except Exception:
        err_lines(None)
        report += ["## 6. TREND variants: failed (see run log)", ""]
    report.append("")

    report += ["## Acceptance check (spec §10) — honest status", "",
               "Targets: WR≥50%, realized RR≥2.0, PF≥1.5, positive OOS, no single-month/year dependence. "
               "Judge from WF OOS + valid/test tables above; Phase 5 integrates only families that pass "
               "walk-forward scrutiny, and reports failures plainly."]
    with open(os.path.join(OUT, "finalists.json"), "w") as fh:
        json.dump(finalists, fh, indent=1)
    with open(os.path.join(OUT, "validation_report.md"), "w") as fh:
        fh.write("\n".join(report))
    log(f"phase4 done in {time.time() - T0:.0f}s")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        err_lines(None)
        raise
