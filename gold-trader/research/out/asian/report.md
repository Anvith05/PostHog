# Asian-session research — engine rules on real XAU/USD (Dukascopy bid ticks → M1)

Window 2025-01-01 → 2026-05-31 · 366 GMT weekdays · Asian session 00:00–08:00 GMT
Engine: unmodified rules/costs (spread + $0.06 commission, 1% risk, 1:3, stop-first); equity from $5,000
NY sanity check on this data pipeline: SELL entry 4306.26 stop 4314.61 R 8.34 exit target 4281.24 pnl 122.55 [journal 2025-10-17: SELL entry 4336.58 stop 4344.75 R 4.76 target exit 4283.19 +137.70]
Dataset complete: True

## BT1 — the SAME strategy anchored to the Asian open (00:00 GMT candle)
Range = 00:00 GMT candle · confirm 00:01–00:29 GMT · order life 30 min · hard flat 08:00 GMT.

| run | trades | WR | PF | net P&L | total R | avg R | maxDD | final equity |
|---|---|---|---|---|---|---|---|---|
| filter 10x spread $0.45 | 57 | 24.6% | 0.86 | $-298.41 | -7.5 | -0.13 | $697.41 | $4701.59 |
| filter 6x spread $0.45 | 102 | 24.5% | 0.85 | $-544.12 | -18.0 | -0.18 | $1257.32 | $4455.88 |
| filter 4x spread $0.45 | 157 | 24.8% | 0.76 | $-1192.7 | -32.6 | -0.21 | $1676.25 | $3807.3 |
| filter 3x spread $0.45 | 183 | 26.8% | 0.84 | $-958.91 | -29.3 | -0.16 | $1882.05 | $4041.09 |
| filter 3x spread $0.80 | 114 | 24.6% | 0.73 | $-1117.4 | -34.7 | -0.3 | $1624.51 | $3882.6 |

## BT2 — 5-min Order Block + H1/H4 EMA20 confluence after the Asian open
Bullish OB = bearish M5 candle + impulse closing above it and the prior-12 high; zone retrace entry only after the BOS candle closes; stop beyond OB ±0.05; target 3R; R ≥ 1.5; zone expiry 90 min; max 3/day; hard flat 08:00 GMT.

| run | trades | WR | PF | net P&L | total R | avg R | maxDD | final equity |
|---|---|---|---|---|---|---|---|---|
| OB spread $0.45 | 132 | 40.9% | 1.5 | $2356.1 | 56.1 | 0.42 | $487.58 | $7356.1 |
| OB spread $0.80 | 132 | 40.9% | 1.32 | $1507.92 | 39.2 | 0.3 | $556.77 | $6507.92 |

## Baselines (NY session, same engine, for comparison)

| strategy | trades | WR | PF | net | final equity |
|---|---|---|---|---|---|
| NY 09:30 ORB — 17-month tick re-run (journal) | 50 | 38.0% | 1.58 | +$952.61 | $5,952.61 |
| NY 09:30 ORB — original FTMO study | 85 | 42.4% | 1.82 | +51.5R | — |