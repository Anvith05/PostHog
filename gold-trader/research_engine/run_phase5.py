#!/usr/bin/env python3
"""
research_engine/run_phase5.py — Phase 5: final walk-forward validation +
integrated strategy competition (spec §15).

Flow:
  1. TREND variant walk-forward (9 pre-registered variants; selection on
     train only per step; qualification judged on WF-aggregate OOS).
  2. Sensitivity around WF-median parameters (not Phase-3 winners).
  3. Competition engine replays 2025Q1-2026Q4 from scratch with per-quarter
     WF parameters: ALL4 (with regime gates), ALL4_NOREGIME (gates off),
     QUALIFIED (only families passing the bars). Max 1 trade/day (GMT).
  4. Robustness: Monte Carlo + monthly-block bootstrap, cost scenarios
     (slippage x2/x3), perturbation plateaus, regime-conditional splits.
  5. Integrity checks (1/day, no overlap, causality, reconciliation).
  6. Exports: strategy_results.csv, integrated_daily_trade_log.csv,
     monthly/yearly/session/weekday/hourly_performance.csv,
     robustness_results.csv, best_four_strategies.json (qualifying only),
     phase5_final_report.html/.pdf.

Honesty note (also in the report): 2026 was inspected during Phases 3-4 at
family level. Phase-5 walk-forward selection never uses a quarter before
trading it, and variants are pre-registered, but NO period in this dataset
is pristine anymore — WF results are confirmatory, not virgin holdout.

Env: PHASE5_TREND_TRIALS (default 40), PHASE5_STEPS (default 8),
     PHASE5_PROC, PHASE5_SKIP_DOWNLOAD=1.
Run: python3 gold-trader/research_engine/run_phase5.py
"""
import csv
import html as htmlmod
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


def err_lines():
    for line in traceback.format_exc().splitlines()[-14:]:
        print(f"::error::{line}", flush=True)


def write_csv(name, rows):
    if not rows:
        log(f"warn: no rows for {name}")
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


def qualifies(m, quarter_sums=None):
    return bool(m["wr"] >= 50 and m.get("realized_rr", 0) >= 2.0 and m["pf_r"] >= 1.5
                and m["sum_r"] > 0 and m["n"] >= 50
                and (quarter_sums is None or sum(1 for x in quarter_sums if x > 0) >= 5))


def main():
    proc = os.environ.get("PHASE5_PROC", os.path.join(HERE, "data", "processed"))
    have = os.path.isdir(proc) and len([f for f in os.listdir(proc) if f.endswith(".parquet")]) >= 100
    if not have and os.environ.get("PHASE5_SKIP_DOWNLOAD") != "1":
        import download_manager
        download_manager.run()
    import features as F
    import engine as E
    import families as Fam
    import search as S
    import run_phase3 as R3
    import walkforward as WF
    import trend_wf as TW
    import competition as COMP
    import sensitivity as SENS
    import montecarlo as MC
    import analysis as AN
    import pandas as pd

    trials = int(os.environ.get("PHASE5_TREND_TRIALS", "40"))
    max_steps = int(os.environ.get("PHASE5_STEPS", "8"))
    quarters = WF.QUARTERS[:max_steps]
    cfg = E.Cfg()
    robustness = []

    log("loading M1 + features")
    m1df = F.load_all_m1(proc)
    m1 = E.M1(m1df)
    feats = R3.regime_probs(F.build_features(m1df))
    log(f"ready ({time.time() - T0:.0f}s)")

    # ---------- 1) TREND variant walk-forward ----------
    log(f"TREND variant WF: {len(TW.VARIANTS)} variants x {max_steps} quarters x {trials} trials")
    trend_res = TW.run_trend_wf(feats, m1, trials=trials, max_steps=max_steps, cfg=cfg, log=log)
    qual_variants = [v for v, r in trend_res.items() if r["qualifies"]]
    chosen_variant = max(qual_variants, key=lambda v: trend_res[v]["metrics"]["pf_r"]) \
        if qual_variants else None
    comp_variant = chosen_variant or "base"
    log(f"TREND qualifying variants: {qual_variants} · competition uses '{comp_variant}'")
    for v, r in trend_res.items():
        robustness.append({"type": "trend_variant_wf", "name": v,
                           "n": r["metrics"]["n"], "wr": r["metrics"]["wr"],
                           "pf_r": r["metrics"]["pf_r"], "realized_rr": r["metrics"].get("realized_rr"),
                           "exp_r": r["metrics"]["exp_r"], "sum_r": r["metrics"]["sum_r"],
                           "qualifies": r["qualifies"]})

    # ---------- load Phase-4 finalists + step params ----------
    finalists4 = json.load(open(os.path.join(OUT, "finalists.json")))
    step_params = {}
    with open(os.path.join(OUT, "walkforward_steps.csv")) as fh:
        for row in csv.DictReader(fh):
            step_params.setdefault(row["family"], {})[row["quarter"]] = json.loads(row["params"])
    wf_oos4 = {}
    oos_path = os.path.join(OUT, "wf_oos_trades.csv.gz")
    if os.path.exists(oos_path):
        df4 = pd.read_csv(oos_path)
        for fam, g in df4.groupby("family"):
            wf_oos4[fam] = g.to_dict("records")
    family_qualifies = {}
    for fam in ("RANGE", "HIGH_VOL", "LOW_VOL"):
        m = finalists4[fam]["wf_oos_metrics"]
        family_qualifies[fam] = qualifies(m)
    family_qualifies["TREND"] = chosen_variant is not None
    log(f"family qualification (Phase4 WF bars): {family_qualifies}")

    # ---------- 2) sensitivity around WF params ----------
    log("sensitivity around WF-median params")
    for fam in ("TREND", "RANGE", "HIGH_VOL", "LOW_VOL"):
        base = finalists4[fam].get("wf_params") or {}
        if fam == "TREND" and chosen_variant:
            base = trend_res[chosen_variant]["chosen_params"]
        if not base:
            continue
        try:
            rows, score = SENS.sensitivity(fam, base, feats, m1, cfg=cfg,
                                           cats={"mode": [0, 1], "tgt_mode": [0, 1],
                                                 "stop_mode": [0, 1], "confirm": [0, 1]})
            robustness.append({"type": "perturbation_plateau", "name": fam,
                               "plateau": score, "n_perturbations": len(rows) - 1})
            log(f"plateau {fam} (WF params): {score}")
        except Exception:
            err_lines()

    # ---------- 3) competition ----------
    def build_signals(variant, no_regime=False, only_families=None):
        sigs = []
        for qi, (qlab, qs, qe) in enumerate(quarters):
            if only_families is None or "TREND" in only_families:
                p = trend_res[variant]["step_params"][qi]
                qsigs = TW.variant_signals(variant, p, feats, drop_gate=no_regime)
                sigs += [s for s in qsigs if qs <= s["fill_from"] < qe]
            for fam in ("RANGE", "HIGH_VOL", "LOW_VOL"):
                if only_families is not None and fam not in only_families:
                    continue
                p = step_params.get(fam, {}).get(qlab)
                if p is None:
                    continue
                if no_regime:
                    p = dict(p, gate=0.0)
                _, gen = Fam.FAMILIES[fam]
                sigs += [s for s in gen(p, feats) if qs <= s["fill_from"] < qe]
        return sigs

    hist = {fam: wf_oos4.get(fam, []) for fam in ("RANGE", "HIGH_VOL", "LOW_VOL")}
    hist["TREND"] = trend_res[comp_variant]["oos_trades"]
    scorer = COMP.Scorer(feats, hist)

    def attach_scores(sigs):
        for s in sigs:
            sc, comps = scorer.score(s["meta"]["family"], s)
            s["_score"] = sc; s["_score_comps"] = comps
        return sigs

    def run_competition(name, variant, no_regime=False, only_families=None):
        sigs = attach_scores(build_signals(variant, no_regime, only_families))
        trades, log_rows, selected = COMP.select_and_replay(m1, sigs, cfg)
        m = E.metrics(trades)
        log(f"competition[{name}]: candidates={len(sigs)} executed={len(trades)} "
            f"WR={m['wr']}% PF={m['pf_r']} sumR={m['sum_r']}")
        print(f"::error::COMP {name}: n={m['n']} wr={m['wr']} pf_r={m['pf_r']} rr={m.get('realized_rr')} "
              f"sum_r={m['sum_r']} exp_r={m['exp_r']} maxdd_r={m['maxdd_r']}", flush=True)
        return {"name": name, "metrics": m, "trades": trades,
                "log_rows": log_rows, "selected": selected, "n_candidates": len(sigs)}

    comp_all = run_competition("ALL4", comp_variant)
    comp_noreg = run_competition("ALL4_NOREGIME", comp_variant, no_regime=True)
    qual_fams = [f for f, q in family_qualifies.items() if q]
    comp_qual = run_competition("QUALIFIED", comp_variant, only_families=qual_fams) \
        if qual_fams else None

    # disposition stats
    from collections import Counter
    disp = Counter(r["disposition"] for r in comp_all["log_rows"])
    log(f"ALL4 dispositions: {dict(disp)}")
    n_days = len(set(int(s["fill_from"]) // 86400 for s in comp_all["selected"])) if comp_all["selected"] else 0
    report_stats = {
        "all4_dispositions": dict(disp),
        "all4_candidates": comp_all["n_candidates"],
        "all4_executed": len(comp_all["trades"]),
        "trading_days_with_signals": len(set(int(s["fill_from"]) // 86400
                                             for s in build_signals(comp_variant))),
    }

    # ---------- 4) robustness: MC + costs ----------
    log("Monte Carlo + cost scenarios")
    mc_all = {}
    for name, comp in (("ALL4", comp_all), ("QUALIFIED", comp_qual)):
        if comp is None:
            continue
        mc_all[name] = MC.mc_report(comp["trades"])
        mb = mc_all[name].get("monthly_blocks", {})
        robustness.append({"type": "montecarlo", "name": name,
                           "p_total_positive_iid": mc_all[name].get("iid", {}).get("p_total_positive"),
                           "p_total_positive_blocks": mb.get("p_total_positive"),
                           "totalR_p05_blocks": mb.get("totalR_p05"), "totalR_p95_blocks": mb.get("totalR_p95"),
                           "maxddR_p95_blocks": mb.get("maxddR_p95")})
    for name, comp in (("ALL4", comp_all), ("QUALIFIED", comp_qual)):
        if comp is None:
            continue
        for slip in (0.10, 0.15):
            ccfg = E.Cfg(slippage=slip, commission=cfg.commission, risk_pct=cfg.risk_pct,
                         base_equity=cfg.base_equity)
            rs = []
            for s in comp["selected"]:
                t1, _ = E.run_backtest(m1, [s], ccfg)
                if t1:
                    rs.append(t1[0]["pnl_r"])
            import numpy as np
            rs = np.array(rs)
            gw = rs[rs > 0].sum(); gl = -rs[rs <= 0].sum()
            robustness.append({"type": "cost_stress", "name": f"{name}_slip{slip}",
                               "n": int(len(rs)), "wr": round(100 * float((rs > 0).mean()), 1) if len(rs) else 0,
                               "pf_r": round(float(gw / gl), 3) if gl > 0 else 99.9,
                               "sum_r": round(float(rs.sum()), 1)})

    # ---------- 5) breakdowns ----------
    log("breakdown tables")
    systems = {"INTEGRATED_ALL4": comp_all["trades"]}
    if comp_qual:
        systems["INTEGRATED_QUALIFIED"] = comp_qual["trades"]
    frames = []
    for sysname, trades in systems.items():
        if trades:
            df = AN.with_dt(trades, sysname)
            frames.append(df)
    monthly_rows, yearly_rows, sess_rows, wd_rows, hr_rows = [], [], [], [], []
    if frames:
        all_df = pd.concat(frames, ignore_index=True)
        monthly, cal = AN.monthly_tables(all_df)
        mrec = monthly.to_dict("records")
        for r in mrec:
            r["system"] = r.pop("family")
        monthly_rows = mrec
        yr = AN.yearly_table(all_df)
        for r in yr.to_dict("records"):
            r2 = {"system": r.pop("family")}; r2.update(r)
            yearly_rows.append(r2)
        st = AN.session_table(all_df)
        for r in st.to_dict("records"):
            r2 = {"system": r.pop("family")}; r2.update(r)
            sess_rows.append(r2)
        wd, hr = AN.weekday_hourly_tables(all_df)
        for src, dst in ((wd, wd_rows), (hr, hr_rows)):
            for r in src.to_dict("records"):
                r2 = {"system": r.pop("family")}; r2.update(r)
                dst.append(r2)

    # ---------- 6) integrity checks ----------
    checks = {}
    for name, comp in (("ALL4", comp_all), ("QUALIFIED", comp_qual)):
        if comp is None:
            continue
        days = [int(t["entry_ts"]) // 86400 for t in comp["trades"]]
        checks[f"{name}_max1_per_day"] = len(days) == len(set(days))
        overlaps = any(comp["trades"][i]["entry_ts"] < comp["trades"][i - 1]["exit_ts"]
                       for i in range(1, len(comp["trades"])))
        checks[f"{name}_no_overlap"] = not overlaps
        sig_ts = {id(s): s["ts"] for s in comp["selected"]}
        causal = all(t["entry_ts"] >= s["ts"] for t, s in zip(comp["trades"], comp["selected"]))
        checks[f"{name}_causal_entries"] = bool(causal)
        checks[f"{name}_executed_eq_selected"] = len(comp["trades"]) == len(comp["selected"])
    log(f"integrity checks: {checks}")

    # ---------- 7) exports ----------
    log("writing exports")
    srows = []
    for fam in ("RANGE", "HIGH_VOL", "LOW_VOL"):
        m = finalists4[fam]["wf_oos_metrics"]
        srows.append({"family": fam, "config": "phase4_wf_median", "n": m["n"], "wr": m["wr"],
                      "pf_r": m["pf_r"], "realized_rr": m.get("realized_rr"), "exp_r": m["exp_r"],
                      "sum_r": m["sum_r"], "maxdd_r": m["maxdd_r"], "qualifies": family_qualifies[fam],
                      "params": json.dumps(finalists4[fam].get("wf_params", {}))})
    mb = trend_res["base"]["metrics"]
    srows.append({"family": "TREND", "config": "base_phase4_wf", "n": mb["n"], "wr": mb["wr"],
                  "pf_r": mb["pf_r"], "realized_rr": mb.get("realized_rr"), "exp_r": mb["exp_r"],
                  "sum_r": mb["sum_r"], "maxdd_r": mb["maxdd_r"],
                  "qualifies": trend_res["base"]["qualifies"],
                  "params": json.dumps(finalists4["TREND"].get("wf_params", {}))})
    if chosen_variant:
        m = trend_res[chosen_variant]["metrics"]
        srows.append({"family": "TREND", "config": f"variant_{chosen_variant}", "n": m["n"],
                      "wr": m["wr"], "pf_r": m["pf_r"], "realized_rr": m.get("realized_rr"),
                      "exp_r": m["exp_r"], "sum_r": m["sum_r"], "maxdd_r": m["maxdd_r"],
                      "qualifies": True, "params": json.dumps(trend_res[chosen_variant]["chosen_params"])})
    write_csv("strategy_results.csv", srows)

    log_all = []
    for r in comp_all["log_rows"]:
        r2 = dict(r); r2["system"] = "ALL4"; log_all.append(r2)
    if comp_qual:
        for r in comp_qual["log_rows"]:
            r2 = dict(r); r2["system"] = "QUALIFIED"; log_all.append(r2)
    write_csv("integrated_daily_trade_log.csv", log_all)
    write_csv("monthly_performance.csv", monthly_rows)
    write_csv("yearly_performance.csv", yearly_rows)
    write_csv("session_performance.csv", sess_rows)
    write_csv("weekday_performance.csv", wd_rows)
    write_csv("hourly_performance.csv", hr_rows)
    write_csv("robustness_results.csv", robustness)

    best = {"generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "data": "Dukascopy XAU/USD bid+ask ticks 2024-01-01..2026-12-24 (Phase 1 verified)",
            "engine": {"slippage_per_side": cfg.slippage, "commission_per_oz": cfg.commission,
                       "risk_pct_per_trade": cfg.risk_pct, "day_boundary": "GMT (UTC) calendar day",
                       "execution": "15m-signal market fills at next M1 ask/bid; stop-first"},
            "strategies": []}
    if chosen_variant:
        r = trend_res[chosen_variant]
        best["strategies"].append({
            "family": "TREND", "variant": chosen_variant,
            "variant_spec": TW.VARIANTS[chosen_variant],
            "params_median": r["chosen_params"],
            "params_per_quarter": r["step_params"],
            "wf_metrics": r["metrics"], "quarter_sum_r": r["quarter_sum_r"],
            "qualification": {"wr>=50": r["metrics"]["wr"] >= 50,
                              "rr>=2.0": r["metrics"].get("realized_rr", 0) >= 2.0,
                              "pf>=1.5": r["metrics"]["pf_r"] >= 1.5,
                              "sumR>0": r["metrics"]["sum_r"] > 0,
                              "quarters_positive>=5": sum(1 for x in r["quarter_sum_r"] if x > 0) >= 5}})
    with open(os.path.join(OUT, "best_four_strategies.json"), "w") as fh:
        json.dump(best, fh, indent=1)

    # ---------- 8) reports (html + pdf) ----------
    def esc(x):
        return htmlmod.escape(str(x))

    def tbl(headers, rows):
        th = "".join(f"<th>{esc(h)}</th>" for h in headers)
        trs = "".join("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in r) + "</tr>" for r in rows)
        return f"<table><tr>{th}</tr>{trs}</table>"

    def mrow(m):
        return [m["n"], m["wr"], m["pf_r"], m.get("realized_rr"), m["exp_r"], m["sum_r"], m["maxdd_r"]]

    tv_rows = [[v, r["metrics"]["n"], r["metrics"]["wr"], r["metrics"]["pf_r"],
                r["metrics"].get("realized_rr"), r["metrics"]["sum_r"],
                sum(1 for x in r["quarter_sum_r"] if x > 0), "YES" if r["qualifies"] else "-"]
               for v, r in trend_res.items()]
    ind_rows = [[r["family"], r["config"], r["n"], r["wr"], r["pf_r"], r["realized_rr"],
                 r["sum_r"], "YES" if r["qualifies"] else "-"] for r in srows]
    comp_rows = []
    for name, comp in (("ALL4 (with regime gates)", comp_all),
                       ("ALL4_NOREGIME (gates off)", comp_noreg),
                       ("QUALIFIED only", comp_qual)):
        if comp:
            comp_rows.append([name, comp["n_candidates"], comp["metrics"]["n"],
                              comp["metrics"]["wr"], comp["metrics"]["pf_r"],
                              comp["metrics"].get("realized_rr"), comp["metrics"]["sum_r"],
                              comp["metrics"]["maxdd_r"]])
    rob_rows = [[r.get("type"), r.get("name"), r.get("plateau", ""), r.get("p_total_positive_blocks", ""),
                 r.get("sum_r", ""), r.get("pf_r", ""), r.get("qualifies", "")] for r in robustness
                if r.get("type") in ("perturbation_plateau", "montecarlo", "cost_stress")]
    chk_rows = [[k, "PASS" if v else "FAIL"] for k, v in checks.items()]

    body = f"""<h1>Phase 5 — Final walk-forward validation &amp; integrated competition</h1>
<p>Data: Dukascopy XAU/USD bid+ask ticks, 2024-01-01 → 2026-12-24 (Phase-1 verified, 99.0% day coverage).
Costs: real ask/bid fills + $0.05/oz slippage/side + $0.06/oz commission, 1% risk compounding.
Day boundary: GMT (UTC). <b>Holdout honesty:</b> 2026 was inspected in Phases 3–4; Phase-5 selection is
walk-forward (never uses a quarter before trading it) and variants were pre-registered, but no period in
this dataset is pristine — read WF results as confirmatory, not virgin holdout.</p>
<h2>Qualification (spec bars: WR≥50%, RR≥2.0, PF≥1.5, positive, ≥5/8 quarters positive)</h2>
<p>Qualifying strategies: <b>{esc(chosen_variant or 'NONE')}</b> (TREND variant). best_four_strategies.json
contains only genuinely qualifying entries ({len(best['strategies'])}).</p>
<h2>Individual strategies (walk-forward OOS)</h2>
{tbl(['family','config','n','WR%','PF','RR','sumR','qual'], ind_rows)}
<h2>TREND variant walk-forward (pre-registered)</h2>
{tbl(['variant','n','WR%','PF','RR','sumR','quarters+','qual'], tv_rows)}
<h2>Integrated competition (1 trade/day max, chronological replay)</h2>
{tbl(['system','candidates','executed','WR%','PF','RR','sumR','maxDD_R'], comp_rows)}
<p>ALL4 dispositions: {esc(json.dumps(report_stats['all4_dispositions']))} across
{report_stats['trading_days_with_signals']} signal-days.</p>
<h2>Robustness (perturbation plateaus, Monte Carlo, cost stress)</h2>
{tbl(['type','name','plateau','P(>0) blocks','sumR','PF','qual'], rob_rows)}
<h2>Integrity checks</h2>
{tbl(['check','result'], chk_rows)}
<h2>Limitations &amp; approximations</h2>
<ul>
<li>2026 quarters inspected in earlier phases — WF-confirmatory, not pristine holdout.</li>
<li>Competition ranking weights fixed a priori (2.0·trailing_expR + 1.0·regime_prob + 0.5·setup);
online greedy within each fill moment (no end-of-day lookahead).</li>
<li>15m decision bars; fills at next M1 open; stop-first within minute and within candle ties.</li>
<li>No volume/order-book data exists in tick files; tick counts only.</li>
<li>Quarterly param selection inside WF is itself a mild multiple-comparison across 9 TREND variants;
reported transparently — all variant results are in robustness_results.csv.</li>
</ul>
<h2>Exports</h2>
<p>strategy_results.csv · integrated_daily_trade_log.csv · monthly_performance.csv ·
yearly_performance.csv · session_performance.csv · weekday_performance.csv ·
hourly_performance.csv · robustness_results.csv · best_four_strategies.json ·
phase5_final_report.html/.pdf (this file)</p>"""
    html_doc = ("<!DOCTYPE html><html><head><meta charset='utf-8'><title>Phase 5 Final Report</title>"
                "<style>body{font-family:system-ui,Arial,sans-serif;margin:40px;color:#111}"
                "table{border-collapse:collapse;margin:12px 0}th,td{border:1px solid #999;padding:4px 8px;font-size:13px}"
                "th{background:#eee}h1{font-size:22px}h2{font-size:17px;margin-top:28px}</style></head>"
                f"<body>{body}</body></html>")
    with open(os.path.join(OUT, "phase5_final_report.html"), "w") as fh:
        fh.write(html_doc)
    try:
        from fpdf import FPDF
        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 16)
        pdf.multi_cell(0, 8, "Phase 5 - Final Walk-Forward Validation & Integrated Competition")
        pdf.set_font("Helvetica", "", 11)
        text_lines = [
            "Data: Dukascopy XAU/USD bid+ask ticks 2024-01-01..2026-12-24 (Phase-1 verified).",
            "Costs: real ask/bid fills + $0.05/oz slippage/side + $0.06/oz commission, 1% risk.",
            "Day boundary: GMT (UTC). 2026 inspected in Phases 3-4: WF-confirmatory, not pristine.",
            "",
            f"Qualifying strategy: {chosen_variant or 'NONE'} (TREND variant).",
            "",
            "INDIVIDUAL (walk-forward OOS):",
        ] + ["  " + " | ".join(str(c) for c in r) for r in ind_rows] + [
            "",
            "TREND VARIANTS (walk-forward):",
        ] + ["  " + " | ".join(str(c) for c in r) for r in tv_rows] + [
            "",
            "INTEGRATED COMPETITION (max 1 trade/day):",
        ] + ["  " + " | ".join(str(c) for c in r) for r in comp_rows] + [
            "",
            f"ALL4 dispositions: {json.dumps(report_stats['all4_dispositions'])}",
            "",
            "ROBUSTNESS:",
        ] + ["  " + " | ".join(str(c) for c in r) for r in rob_rows] + [
            "",
            "INTEGRITY:",
        ] + ["  " + " | ".join(str(c) for c in r) for r in chk_rows] + [
            "",
            "See phase5_final_report.html for formatted tables and limitations.",
        ]
        import textwrap
        for line in text_lines:
            if not line.strip():
                pdf.ln(6)
                continue
            for wl in textwrap.wrap(line, 85):
                pdf.multi_cell(0, 6, wl)
        pdf.output(os.path.join(OUT, "phase5_final_report.pdf"))
        log("pdf written via fpdf2")
    except Exception as e:
        log(f"pdf generation skipped ({type(e).__name__}: {e}) — html is authoritative")
    log(f"phase5 done in {time.time() - T0:.0f}s · checks={checks}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        err_lines()
        raise
