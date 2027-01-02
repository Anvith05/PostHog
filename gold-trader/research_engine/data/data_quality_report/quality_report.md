# XAU/USD dataset quality report

Validated 2027-01-02T08:19:18.997999+00:00 · source: Dukascopy bid+ask ticks (Touhid-HZ GitHub archive, MIT) · window 2024-01-01 → 2026-12-24

| metric | value |
|---|---|
| weeks processed | 158 |
| expected trading days | 779 |
| days with ≥300 min | 771 (99.0%) |
| total M1 candles | 1,043,836 |
| total ticks | 222,639,246 |
| duplicate minutes | 0 |
| invalid price rows | 0 |
| crossed bid/ask minutes | 0 |
| mean open spread | $0.5536 · p95 $0.85 |
| abnormal jumps (>$15.0) | 644 |
| holidays identified | 5 · [('2024-01-01', 'New Year'), ('2024-12-25', 'Christmas'), ('2025-01-01', 'New Year'), ('2025-12-25', 'Christmas'), ('2026-01-01', 'New Year')] |
| unexplained no-data days | 3 · [('2024-03-29', 'UNEXPLAINED'), ('2025-04-18', 'UNEXPLAINED'), ('2026-04-03', 'UNEXPLAINED')] |
| thin days (<800 min) | 0 · [] |

## Worst jumps

- 2026-01-29 minute 29495007: $125.09
- 2026-02-02 minute 29499910: $69.62
- 2026-09-04 minute 29808750: $68.84
- 2026-01-30 minute 29496033: $62.96
- 2026-02-11 minute 29513610: $58.26
- 2026-02-02 minute 29499909: $56.47
- 2026-03-23 minute 29571065: $54.68
- 2026-07-14 minute 29733870: $54.57
- 2026-07-02 minute 29716590: $52.13
- 2026-12-04 minute 29939850: $51.53

## Longest within-session gaps (minutes missing)

- 2024-05-27 after minute 28614120: 211 min missing
- 2024-09-02 after minute 28755240: 211 min missing
- 2024-11-28 after minute 28880580: 211 min missing
- 2025-01-20 after minute 28956900: 211 min missing
- 2025-02-17 after minute 28997220: 211 min missing
- 2025-05-26 after minute 29138280: 211 min missing
- 2025-06-19 after minute 29172840: 211 min missing
- 2025-09-01 after minute 29279400: 211 min missing
- 2025-11-27 after minute 29404740: 211 min missing
- 2026-01-19 after minute 29481060: 211 min missing

## Acceptance

**REJECTED** — 644 abnormal jumps — investigate

### Known limitations (documented, not hidden)

- Second independent source unavailable programmatically (Dukascopy direct feed blocked; HistData/TrueFX need manual signup) — internal verification only.
- No volume/order-book data in tick files; per-minute tick count is the only activity proxy.
- Week files are 7-day blocks; aggregation buckets by absolute UTC timestamp so no boundary artefacts are expected (week-boundary continuity asserted by the gap scan above).