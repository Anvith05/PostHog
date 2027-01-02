# Regime detection results (Phase 2)

Labels: forward-4h regime (vol axis vs trailing quantiles; ER≥0.35 trend axis). Splits purged by 16 bars. Features causal at 15m close.

| model | 2026 test accuracy |
|---|---|
| rule baseline (ADX/ATR thresholds) | 0.4937 |
| HistGradientBoosting (30 features) | **0.5369** |

Class balance (all usable bars): {'TREND': 8190, 'RANGE': 21209, 'HIGH_VOL': 21767, 'LOW_VOL': 19237}

## HGB per-class (test)

              precision    recall  f1-score   support

       TREND       0.19      0.24      0.21      2898
       RANGE       0.43      0.42      0.42      6967
    HIGH_VOL       0.73      0.69      0.71      6843
     LOW_VOL       0.65      0.64      0.65      6528

    accuracy                           0.54     23236
   macro avg       0.50      0.50      0.50     23236
weighted avg       0.55      0.54      0.54     23236


## Rule baseline per-class (test)

              precision    recall  f1-score   support

       TREND       0.17      0.21      0.19      2898
       RANGE       0.41      0.28      0.33      6967
    HIGH_VOL       0.65      0.64      0.64      6843
     LOW_VOL       0.57      0.69      0.63      6528

    accuracy                           0.49     23236
   macro avg       0.45      0.46      0.45     23236
weighted avg       0.49      0.49      0.49     23236


## Confusion matrix — HGB (rows=true, cols=pred; order TREND, RANGE, HIGH_VOL, LOW_VOL)

| true\pred | TREND | RANGE | HIGH_VOL | LOW_VOL |
|---|---|---|---|---|
| TREND | 684 | 1182 | 429 | 603 |
| RANGE | 1607 | 2917 | 1143 | 1300 |
| HIGH_VOL | 588 | 1232 | 4699 | 324 |
| LOW_VOL | 699 | 1531 | 123 | 4175 |

## Top permutation importances (test subsample)

- rv_pct: 0.1102
- atr_pct: 0.0447
- hour_utc: 0.0334
- activity_ratio: 0.01
- gap_ema50_200_atr: 0.0092
- h4_slope: 0.0062
- ret_1h_pct: 0.0051
- h4_trend: 0.0032
- h1_slope: 0.0024
- spread_mean: 0.0007

## Notes

- Labels use the forward 4h window; splits purge 16 bars across boundaries.
- Features are causal at bar close. Test split (2026) untouched during fitting.
- Deep sequence models deferred to Phase-3 predictive targets (P(2R before SL)) where the economic target justifies them; trees are the honest first test.