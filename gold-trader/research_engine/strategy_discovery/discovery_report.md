# Strategy discovery — Phase 3 report

## Engine verification (BT2 anchor)

- reproduced: n=131 WR=41.98% PF(R)=1.738 sumR=64.37 (expected n=132 WR=40.9 PF=1.50 +56.1R) → **PASS**
- costs: real bid/ask fills, slippage $0.22/side for the check (≈ original $0.45 spread + $0.06 commission total), stop-first.

## Best candidate per family (train-fit, then untouched splits)

### TREND

params: `{"mode": 0, "adx_min": 23.36461483760189, "gap_min": 0.5503216125606946, "stop_atr": 1.930735358603218, "rr": 3.0558611591717453, "max_hold_h": 13.602099036353186, "gate": 0.0691865090817822, "h0": 7, "h1": 12, "n_break": 30, "mom_min": 1.439242853417767, "rsi_lo": 0.0}`

| split | n | WR% | PF(R) | expR | sumR | maxDD_R | realizedRR |
|---|---|---|---|---|---|---|---|
| train | 104 | 58.65 | 2.086 | 0.2747 | 28.57 | 5.99 | 1.47 |
| valid | 33 | 45.45 | 0.891 | -0.038 | -1.26 | 4.52 | 1.07 |
| test | 70 | 52.86 | 1.087 | 0.0271 | 1.89 | 5.53 | 0.97 |

### RANGE

params: `{"mode": 0, "k_atr": 2.754455517809267, "buf_atr": 0.05309805927179474, "rr": 2.4327861907115693, "tgt_mode": 1, "max_hold_h": 1.0322316811937227, "gate": 0.07004319595444948, "h0": 17, "h1": 21, "rsi_ext": 27.530983507476, "confirm": 0, "n_sweep": 20}`

| split | n | WR% | PF(R) | expR | sumR | maxDD_R | realizedRR |
|---|---|---|---|---|---|---|---|
| train | 73 | 36.99 | 1.737 | 0.4903 | 35.79 | 10.03 | 2.959 |
| valid | 61 | 26.23 | 1.087 | 0.0724 | 4.42 | 15.25 | 3.057 |
| test | 106 | 17.92 | 0.432 | -0.4553 | -48.26 | 49.34 | 1.978 |

### HIGH_VOL

params: `{"atr_pct_min": 0.8404751810342452, "range_k": 1.3599567624699538, "mom_min": 2.5219562985322828, "gap_min": 0.3766321667937763, "stop_atr": 1.7957442132297339, "rr": 3.1886894548601736, "max_hold_h": 5.246784516197888, "gate": 0.3339766781438104, "h0": 6, "h1": 20}`

| split | n | WR% | PF(R) | expR | sumR | maxDD_R | realizedRR |
|---|---|---|---|---|---|---|---|
| train | 114 | 44.74 | 1.28 | 0.1154 | 13.16 | 7.64 | 1.582 |
| valid | 36 | 50.0 | 2.153 | 0.4342 | 15.63 | 3.54 | 2.153 |
| test | 72 | 37.5 | 0.902 | -0.0522 | -3.76 | 14.65 | 1.504 |

### LOW_VOL

params: `{"bbw_max": 0.33149892667899694, "atr_pct_max": 0.30277725219554485, "n_break": 13, "act_min": 0.8593258936059983, "stop_mode": 0, "stop_atr": 0.8360295538228498, "buf_atr": 0.15403555132779673, "rr": 2.2955621790753797, "max_hold_h": 5.7105793012465105, "gate": 0.07567058578021572, "h0": 4, "h1": 7}`

| split | n | WR% | PF(R) | expR | sumR | maxDD_R | realizedRR |
|---|---|---|---|---|---|---|---|
| train | 85 | 58.82 | 1.886 | 0.3072 | 26.11 | 3.07 | 1.32 |
| valid | 20 | 45.0 | 1.093 | 0.033 | 0.66 | 3.89 | 1.336 |
| test | 35 | 40.0 | 0.514 | -0.247 | -8.65 | 15.26 | 0.77 |

## Acceptance targets (spec §10) — honest status

WR ≥ 50% AND realized RR ≥ 2.0 AND PF ≥ 1.5, positive out-of-sample. See candidates.json for all splits; Phase 4 applies walk-forward, Monte-Carlo and sensitivity validation before any candidate is accepted.