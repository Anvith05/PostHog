# Validation report — Phase 4

Walk-forward (expanding train, 3-month steps) is the selection method; all headline metrics below are OUT-OF-SAMPLE. Phase-3 train-fits are shown only where labelled in-sample.

## 1. Walk-forward out-of-sample performance

| family | OOS trades | WR% | PF(R) | expR | sumR | maxDD_R |
|---|---|---|---|---|---|---|
| TREND | 104 | 47.12 | 1.267 | 0.126 | 13.11 | 7.38 |
| RANGE | 434 | 42.4 | 0.877 | -0.0693 | -30.1 | 43.15 |
| HIGH_VOL | 199 | 36.18 | 0.996 | -0.0021 | -0.42 | 17.47 |
| LOW_VOL | 115 | 31.3 | 0.664 | -0.1901 | -21.87 | 32.26 |

## 2. Parameter sensitivity (plateau = share of perturbations with valid+test PF>1)

- TREND: plateau 0.156 (46 perturbations)
- RANGE: plateau 0.0 (38 perturbations)
- HIGH_VOL: plateau 0.225 (41 perturbations)
- LOW_VOL: plateau 0.0 (46 perturbations)

## 3. Monte Carlo (10k sims; monthly-block is the honest interval)

- TREND: P(totalR>0) iid=0.828 blocks=0.907 | block totalR p05/p50/p95 = -3.2/13.1/30.0 | block maxDD_R p95 = 13.3
- RANGE: P(totalR>0) iid=0.111 blocks=0.065 | block totalR p05/p50/p95 = -63.7/-29.2/2.3 | block maxDD_R p95 = 72.3
- HIGH_VOL: P(totalR>0) iid=0.484 blocks=0.472 | block totalR p05/p50/p95 = -27.5/-1.1/29.2 | block maxDD_R p95 = 35.1
- LOW_VOL: P(totalR>0) iid=0.037 blocks=0.042 | block totalR p05/p50/p95 = -42.1/-22.0/-1.0 | block maxDD_R p95 = 44.9

## 4. Monthly / session / weekday (WF OOS)

Calendar-month disable flags need ≥12 trades over ≥2 years (see monthly_analysis.csv).

### Calendar-month flags

- flagged DISABLE-REVIEW: 7 month-strategy cells: HIGH_VOL M4, HIGH_VOL M6, HIGH_VOL M7, HIGH_VOL M9, LOW_VOL M2, RANGE M8, RANGE M12
- best calendar months by sumR: HIGH_VOL M3 (10.2R,n=19), HIGH_VOL M11 (8.2R,n=33), TREND M8 (8.2R,n=11), RANGE M7 (7.1R,n=18), LOW_VOL M5 (5.5R,n=7)
- worst calendar months by sumR: RANGE M12 (-15.0R,n=107), HIGH_VOL M6 (-7.7R,n=21), RANGE M10 (-7.7R,n=121), LOW_VOL M2 (-7.6R,n=15), RANGE M1 (-7.5R,n=10)

## 5. Regime-gate variants (full table in regime_gate_results.csv)

- TREND: train-chosen gate `gate=0.45` → valid PF 1.063 (vs no-gate 1.188), test PF 2.324 (vs 1.443)
- RANGE: train-chosen gate `rule_adx<30_veto` → valid PF 0.992 (vs no-gate 1.358), test PF 0.881 (vs 0.691)
- HIGH_VOL: train-chosen gate `gate=0.3` → valid PF 3.004 (vs no-gate 3.004), test PF 1.145 (vs 1.145)
- LOW_VOL: train-chosen gate `gate=0.6` → valid PF 0.568 (vs no-gate 1.22), test PF 0.48 (vs 0.738)

## 6. TREND structural variants (pre-registered; params from WF)

| variant | train PF | valid PF | test PF | test WR | test sumR |
|---|---|---|---|---|---|
| V0_base | 1.51 | 1.077 | 1.822 | 43.75 | 13.8 |
| V1_rr3.0 | 1.606 | 0.956 | 1.939 | 43.75 | 15.77 |
| V2_rr2.0 | 1.454 | 0.816 | 2.205 | 53.12 | 16.6 |
| V3_trail1.0 | 1.374 | 0.903 | 1.894 | 58.82 | 11.41 |
| V4_trail1.5 | 1.462 | 0.893 | 2.667 | 56.25 | 21.3 |
| V5_session_13_21 | 2.082 | 1.602 | 3.162 | 55.56 | 14.56 |
| V6_gate0.5 | 1.471 | 1.159 | 2.736 | 50.0 | 16.92 |
| V7_coststress | 1.468 | 1.061 | 1.806 | 43.75 | 13.61 |

Train-best 8h session window: (13, 21)

## Acceptance check (spec §10) — honest status

Targets: WR≥50%, realized RR≥2.0, PF≥1.5, positive OOS, no single-month/year dependence. Judge from WF OOS + valid/test tables above; Phase 5 integrates only families that pass walk-forward scrutiny, and reports failures plainly.