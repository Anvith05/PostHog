# The Best-Documented Gold Strategy: NY 09:30 One-Minute Opening Range Breakout (2R)

*Chosen as "best" on evidence quality, not just headline profit: longest honest audit, complete rules, out-of-sample half, coin-flip and random-minute baselines, target robustness, and a measured spread cost. Source: [FxBacktest, "Gold Trading Strategies: XAUUSD Setups With Real Results"](https://fxbacktest.app/gold-trading-strategies/).*

---

## The rules (exact, no indicators)

1. **Instrument & chart:** XAU/USD, 1-minute (M1) candles, Dukascopy data, New York time.
2. **09:30 candle:** mark the high and low of the 1-minute candle that opens at 09:30 NY (US stock market open). That range = **1R** (your risk).
3. **Entry window:** from 09:31 to 09:59, take the **first** candle that trades through the high or the low.
   - Through the high → **buy** at the high.
   - Through the low → **sell** at the low.
   - **One trade per day**, weekdays only. If a single candle breaks both sides, it is counted as a −1R loss.
4. **Stop:** the opposite end of the 09:30 range (1R away).
5. **Target:** 2R (twice the range height) beyond the entry.
6. **Time exit:** close anything still open at 16:00 NY.
7. **Tie rule:** if a candle touches both stop and target, the stop wins (conservative).
8. **Cost control:** only trade if the 09:30 range is comfortably larger than your broker's spread — the audit suggests **range > spread × 10**. Skip high-impact news (CPI, NFP, FOMC).

### A real trade from the study (Thursday 4 June 2026, NY time)

| Step | Price / time |
|---|---|
| 09:30 candle | High **4506.44**, Low **4502.22** → 1R = **$4.22** |
| 09:34 first break above high | **Buy 4506.44** |
| Stop | **4502.22** (risk $4.22/oz) |
| Target (2R) | **4514.90** (reward $8.44/oz) |
| 09:45 | Target hit → **+2R** (11 minutes) |

Median trade length in the whole test: **3 minutes**.

---

## The results (Jan 2016 – Sep 2026, 2,773 trades)

| Metric | Result |
|---|---|
| Total | **+258.9R before costs** (+0.093R per trade) |
| Outcomes | 35.0% hit 2R, 33.3% break even, 63.5% stopped out, 1.5% time exit |
| In-sample 2016–20 | **+162.2R** (1,290 trades, 37.6% win) |
| Out-of-sample 2021–26 | **+96.7R** (1,483 trades, 35.5% win) |
| Year-by-year | **10 of 11 years positive**; only 2024 negative (−7.3R) |
| Both sides | 1,417 buys **+96.6R**, 1,356 sells **+162.3R** |
| Coin-flip direction (same entries/distances) | **−87.2R** — strategy beat it in **100% of 400 runs** |
| Random-minute range baseline (100 runs) | avg **+215.1R**, middle 90% **[+104.7R, +336.4R]** |

**Robustness to target** (all positive in both halves, all beat coin flip):
- 1:1 → +152.3R (52.8% win)
- 2:1 → +258.9R (36.5% win)
- 3:1 → +277.9R (27.6% win)

---

## The catch — read this before doing anything

- **The cost numbers are real and brutal.** Over the last 12 months (258 trades, Oct 2025–Sep 2026): **+41.9R gross − 32.8R spread = +9.1R net** → **+0.035R per trade** (+$3.50 per $100 risked), *before* commission and slippage. The measured median NY-open spread was **$0.61/oz**.
- **1R was a median $1.13 over the full 10.7 years**, rising to **$5.07 in the last 12 months** as gold's price climbed. That means earlier years' tiny ranges would have been very expensive relative to the $0.61 spread — and earlier spreads were **not** measured. So the headline +258.9R is a *before-cost* figure and overstates what was actually tradeable.
- **09:30 is not proven special.** Random-minute ranges averaged +215.1R and +258.9R falls inside that range. The real edge is *"follow the first break of a short gold range with a 2–3R target during liquid hours"*, not a magic opening minute.
- **If your broker's gold spread is wider than $0.61 at the NY open, this rule may not be profitable at all.**

### Improvements the audit suggests testing
1. **Skip small ranges** — require the 09:30 range ≥ 10× your spread, so the fixed spread is a small fraction of 1R.
2. **Use 3:1** — highest gross and pays the spread on the same number of trades.
3. **Test the London open (03:00 NY)** — random-minute results suggest other minutes work too.

---

## Why this over the other high-performing gold claims

| Candidate | Headline | Why it isn't the top pick |
|---|---|---|
| Singha et al. (arXiv:2511.08571), daily EMA-slope + 50d momentum, vol target 15% | OOS Sharpe **2.88**, DD 0.52%, 43% CAGR, 2015–25 walk-forward | Unreplicated preprint; internally inconsistent α (2.25% in §9 vs ~37% in abstract); 16.5× vol scaling from 0.91% realized vol with no roll/financing detail |
| Bhatti (SSRN 6650958), 15-min VWAP + EMA200/50 | Sharpe **3.99**, +102.2%, DD 5.1%, 247 trades in 2024 | "Simulated backtest" with *parameterised* outcome probabilities rather than a real tick replay; unrefereed |
| h1 slow-momentum × cubic (gold-strategy-validation, Phase 5) | **21.1% CAGR, Sharpe 2.40 [1.26, 3.46], DD −2.7%**, 2× spread | Only **346 days**; selected after seeing all 27 strategies; no deflated Sharpe for the Phase 2 grid search |
| Bartsch et al. (IRFA 2020), 24-month momentum | 0.53–0.61%/mo net of 0.2% friction, survives SPA | Most rigorous *swing* result, but ~1 trade/month and long cash periods — lower excitement, real durability |
| XAUUSDGlobal daily EMA pullback swing | 96 trades 2005–26, ~+0.38R/trade gross, 2R target | **2015–23 was 0.00R over 36 trades**; ~10 years with no new equity high; costs/swap excluded |

**Bottom line:** If you want one gold strategy with genuine, verifiable, cost-aware results across a decade, it's the **NY opening-range breakout with 2–3R target, filtered so the range is at least 10× your spread**. Expect a small positive expectancy (~+0.03–0.09R/trade), not a miracle. If you want the *most academically robust* swing alternative, use **12–24 month trend following** (sit in cash when gold's long-term trend is down).

*Research summary, not investment advice.*
