# Backtest Analysis: Gold Intraday ORB & Swing Strategies on TradeifyFX Conditions
### Real historic data, real broker costs — January 2025 to May 2026 (intraday) and June 2004 to May 2026 (swing)

*Research analysis, not investment advice. Scripts: `backtest/orb_backtest.py`, `backtest/swing_backtest.py`, `backtest/make_figures.py`. Raw results: `research/results/` (JSON summaries, trade logs, equity curves).*

---

## 1. Test setup

**Data (real, not simulated):**
- **Intraday:** 480,087 one-minute XAU/USD bars exported from a live FTMO MT5 server, 2025-01-02 → 2026-05-15 (~16.4 months, 353 trading days, mid-price OHLC, tick-volume). Timestamps verified as NY+7 server time via the daily session break (17:00 ET close) and the volume fingerprint of the US equity open.
- **Swing:** daily OHLC, 2004-06-11 → 2026-05-15 (5,633 days): MT5 daily quotes 2004–2024 spliced with daily bars derived from the FTMO minute data 2025–2026.
- **Spread profile:** measured hourly spread distribution from a live FTMO account (8 trading days, ~184k minute snapshots). XAU/USD median spread by hour: **$0.41–0.53/oz**; p95 ≈ $0.49–0.57; max observed $2.81 (news/illiquid hour).

**Cost model — built from the TradeifyFX table you provided:**

| Cost | Value used | Notes |
|---|---|---|
| Commission | **$0.06/oz round trip** ($3/lot/side, 100 oz/lot) | Charged every trade |
| Spread | Hour-specific measured p50 (avg **$0.513/oz** charged across all ORB trades); sensitivity run at $0.30/$0.45/$0.60/$0.80 | "Variable, often exceeds 30 points ($0.30)" ✓ matches |
| Swap | Year-specific: Fed funds avg + ~3% markup, floor 3% (2026 ≈ 7.0–7.5%/yr ≈ −$0.95/oz/night, matching FTMO's current −95 points/lot/night) | Only on overnight positions |
| Leverage/margin | **1:15** evaluation accounts; position size capped so margin ≤ 90% of equity | 1:5 live would cap sizes ~3× harder |
| Min lot | **1 oz** (0.01 lots) | Binding constraint for small accounts on swing stops |
| Execution | Mid-price triggers/fills; stop-first on same-candle touches; spread+commission deducted once per round trip; **no slippage, no gap fills, no news-calendar skips** | Optimistic; see caveats |

---

## 2. Intraday: NY 09:30 Opening Range Breakout

Rules as specified: 09:30 NY candle = range (1R); first break 09:31–09:59 → buy/sell; stop = opposite end; target 2R (variants 1R/3R); flat by 16:00 NY; one trade/day; both-sides-break = −1R.

**The spread filter I recommended (range ≥ 10 × spread) is what decides everything:**

| Variant | Trades | Win rate | Avg net R | Total net R | PF | Final equity* | CAGR* | Max DD* | Sharpe |
|---|---|---|---|---|---|---|---|---|---|
| 2R, **no filter** | 353 | 38.2% | **−0.079** | **−27.9R** | 1.11 | $8,804 | −8.3% | −22.7% | −0.74 |
| 1R, no filter | 353 | 54.7% | −0.133 | −46.9R | 0.96 | $8,093 | −13.7% | −23.5% | −1.91 |
| 3R, no filter | 353 | 29.2% | −0.059 | −20.9R | 1.14 | $9,063 | −6.4% | −23.4% | −0.42 |
| **1R, ≥10×s** | 92 | 58.7% | +0.098 | **+9.0R** | 1.16 | $10,469 | +3.7% | −3.8% | 1.00 |
| **2R, ≥10×s** | 92 | 42.4% | +0.196 | **+18.0R** | 1.29 | $10,893 | +6.7% | −3.6% | 1.18 |
| **3R, ≥10×s** | 92 | 34.8% | **+0.315** | **+29.0R** | **1.45** | **$11,375** | +10.0% | −3.4% | 1.36 |
| 2R, ≥20×s | 22 | 40.9% | +0.187 | +4.1R | 1.23 | $10,200 | +1.8% | −1.8% | 0.70 |
| *Buy & hold gold* | — | — | — | — | — | *$17,080* | *46.5%* | *−18.5%* | — |

\* Equity curves with $10,000 start, 0.5% risk/trade, compounding, margin-capped.

**The mechanism, in one number:** the 09:30 candle's median height was **$3.08** (p25 $1.93, p75 $5.18) against an average charged spread+commission of **$0.57**. Unfiltered, costs are ~19% of average 1R — that turns +52R gross into −27.9R net. The ≥10× filter (range ≥ ~$5.13) cuts costs to ≤10% of R and skips 74% of days.

**Baselines (all with the same costs):**
- **Coin-flip direction** on the same filtered entries, 100 runs: **−40.9R average** [p10 −54R, p90 −30R]. The strategy's +18R comes from the direction of the break being genuinely informative.
- **Random-minute range** (03:00–14:30 NY) with the same ≥10× filter, 30 runs: **−3.8R average** [−10.8R, +2.7R]. The 09:30 window adds real net value beyond the filter (+18R vs −3.8R), though its gross edge (+25R mid) is modest.
- Costs kill the random-minute idea completely when unfiltered (avg −161R net despite +21.6R gross).

**Spread sensitivity (2R, ≥10× filter — note the filter tightens as spread rises):**

| Spread | Trades | Total net R |
|---|---|---|
| $0.30 | 184 | +34.0R |
| $0.45 | 111 | +30.7R |
| $0.60 | 65 | +11.1R |
| $0.80 | 35 | +7.4R |

Positive at every level, but the trade count and profit shrink fast. **If TradeifyFX's real NY-open spread is much above ~$0.60, the edge nearly vanishes.**

**The uncomfortable year split (3R filtered): 2025 +2.3R net (31 trades) → 2026 +26.7R net (61 trades).** 2025 was barely break-even even with the filter; essentially all the profit came from 2026's high-volatility bull leg (gold $2,625 → $4,540, buy & hold +70.8% in this window). Unfiltered, 2025 was a bloodbath: **−49.4R net**.

### Anatomy of the winning configuration (3R, range ≥ 10× spread) — full spec sheet

| Dimension | Value |
|---|---|
| Backtest window | 2025-01-02 → 2026-05-15 (16.4 months, 353 trading days); first qualifying trade 2025-04-03 → **13.2 active months** |
| Data / timeframe | 1-minute XAU/USD OHLC (FTMO MT5, mid-price), NY time via NY+7 server offset |
| Signal window | 09:30 NY 1-min candle = range; entry 09:31–09:59 NY on first break (median entry 1 min after open); flat by 16:00 NY |
| Filter | 09:30 range ≥ 10 × broker spread (≈ $5.13 at $0.51). 353 days → 112 pass → **92 traded** (20 passed days had no break within 30 min) |
| Months with zero trades | Jan–Mar 2025, Jul–Sep 2025 (ranges too small to pass filter — strategy self-parks in quiet regimes) |
| Risk per trade | **0.5% of equity** ($50 on $10k start, $57 at end), compounding |
| Reward:Risk | **Fixed 1:3** (stop = 1× range = $6.46 median on traded days; target = 3× range) |
| Position size | Median **7.4 oz** (min 1.9, max 10.8) = ~$33,900 notional, ~$2,260 margin at 1:15 (~23% of equity; peak 32%) |
| Costs per trade | Spread $0.51 + commission $0.06 = **$0.57 ≈ 5.9% of median R** (vs ~19% unfiltered) |
| Outcomes | 32 target hits (+2.92R avg net) · 57 stops (−1.08R avg net incl. cost) · 3 both-side breaks (−1R) |
| Win rate | **34.8% actual vs 26.5% breakeven** needed at 1:3 with these costs |
| Total / per trade | **+29.0R net** = +$1,375 on $10k (**+13.8% in 13.2 months**, CAGR 10.0%); avg +0.315R (~$2.74) per trade |
| Monthly profile | Best +13.9R (Feb 2026, 17 trades) · worst −3.3R (May 2025) · Feb–Mar 2026 contributed +23.8R of the +29R |
| Streaks | Longest 7 consecutive losses ≈ −3.5% equity = the −3.4% max drawdown |
| Execution assumptions | Stop-first ties, fill at trigger level, spread+commission once per round trip, no slippage, no news-skips (optimistic-middle) |



**Margin reality on TradeifyFX:** with the filter, peak margin use was ~33% of equity at 1:15 — comfortable on evaluations. On **1:5 live accounts the same size would be margin-constrained ~3× earlier**, forcing smaller size and lower risk utilization.

![ORB equity curves](figures/orb_equity.png)
![ORB cumulative R, gross vs net](figures/orb_cumR.png)

---

## 3. Swing: monthly momentum and EMA pullback (2004–2026, 21.9 years)

### Monthly momentum (long when trailing return > 0, else cash; evaluated at each month-end, executed next month; realistic swap charged daily while long)

| Strategy | CAGR | Total | Max DD | Sharpe | Exposure | Switches |
|---|---|---|---|---|---|---|
| **Buy & hold gold** | **11.9%** | +1,082% | −44.6% | 0.72 | 100% | 1 |
| Momentum 3m | 4.9% | +186% | −45.4% | 0.41 | 61% | 72 |
| **Momentum 6m** | **7.3%** | +368% | **−32.7%** | 0.55 | 69% | 41 |
| Momentum 12m | 6.8% | +325% | −41.1% | 0.50 | 68% | 31 |
| Momentum 12m, swap ×0.5 | 8.2% | +460% | −36.6% | 0.58 | 68% | 31 |
| Momentum 12m, swap ×1.5 | 5.5% | +222% | −46.3% | 0.42 | 68% | 31 |

**The honest headline: on retail swap costs, momentum did NOT beat buy-and-hold gold in 2004–2026 on return — it's a drawdown-reduction tool.** Best variant (6m) cut max drawdown from −44.6% to −32.7% but earned ~40% less total. Why: the swap drag (~2–3%/yr on ~68% exposure) compounds brutally over 22 years, and gold's huge 2019–2026 rally punished every flat period. The published academic edge (Bartsch et al.: 12m momentum 0.53–0.61%/mo vs 0.31%/mo buy-and-hold, net of just 0.2% friction, 1990–2015) implicitly assumes *institutional* financing costs — at retail swap rates the edge is mostly eaten. This sample also lacks a true multi-year bear (worst was 2013–15), which is where momentum earns its keep.

### EMA pullback swing (trend up: EMA50>EMA200 & close>EMA50 → pullback to EMA21 → buy-stop at prior day's high within 5 days → stop = setup low − 0.4×ATR14 → target 2R/3R or exit on close<EMA50; 1% risk/trade)

| Variant | Trades | Win rate | Avg R gross | **Avg R net** | Total net R | PF | CAGR | Max DD | Sharpe | Exposure | Median hold |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Pullback 2R | 138 | 40.6% | +0.217 | **+0.089** | +12.2R | 1.12 | 0.5% | −8.9% | 0.15 | 32% | 10 nights |
| Pullback 3R | 104 | 35.6% | +0.423 | **+0.224** | +23.3R | 1.25 | 0.8% | −9.5% | 0.23 | 43% | 14 nights |
| Pullback 2R, EMA50 exit | 177 | 33.9% | +0.224 | **+0.129** | +22.8R | 1.28 | 1.0% | −6.5% | 0.31 | 26% | 7 nights |

Period consistency (net R): pull2R: 2005–14 −0.8 / 2015–23 +1.8 / 2024–26 +11.2. Pull3R: +8.4 / −3.4 / +18.4. **EMA50-exit variant: +8.9 / +4.4 / +9.5 — the only one positive in all three eras.**

**Cost decomposition (the key insight): on the 2R variant, gross edge of +0.217R/trade became +0.089R after costs — spread+commission+swap consumed ~59% of the gross edge.** For a 10-night hold at 2026 rates, swap alone (~$0.9/oz/night) is roughly **2× the entire round-trip spread+commission**. Overnight financing — not the entry signal — is the mountain retail gold swing traders must climb.

![Momentum vs buy & hold](figures/swing_momentum.png)
![Pullback equity and cost decomposition](figures/swing_pullback.png)

---

## 4. What this means on a TradeifyFX account specifically

- **Minimum-lot trap:** a $10,000 account risking 1% ($100) against a typical pullback stop (~$100–150/oz) needs 0.7–1.0 oz — at or below the 1 oz minimum. Trading the minimum lot silently raises your risk to ~1.5%. The backtest flagged 3–6 such trades; you need **~$15k+** to size swing trades properly at 1% risk.
- **Commission is small; swap is not.** $6/lot round trip is trivial next to $0.45 spread — but holding 1 oz for 10 nights costs ~$9 in swap at 2026 rates, i.e. more than everything else combined. The longer you hold, the more the strategy must earn just to pay rent.
- **News spread risk:** the measured spread table is a calm week's median. On CPI/FOMC days spreads spike (observed max $2.81/oz) — the backtest did not skip news days, so live results on announcement days will be worse than modeled. Keep the 15-minute news blackout.
- **1:5 live leverage is the hidden swing-killer:** the 1:15 evaluation margin comfort disappears at 1:5 — a 1 oz position at $4,500 requires $900 margin; a properly-sized multi-oz swing portfolio gets constrained fast.

---

## 5. Caveats — read before trusting any number above

1. **The intraday window is 16.4 months of an exceptional bull market.** The filtered ORB made +18R/+29R net, but 2025 alone was ≈ break-even. This is a volatility-regime bet, not a law of nature. Buy & hold did +70.8% in the same window with −18.5% DD — intraday must be judged against that, and it lost that comparison on return.
2. **Fills are modeled, not real:** mid-price resampled bars, spread deducted once, no stop slippage, no weekend gaps, limit fills assumed at level. The original audit showed the same London-breakout rule flipping from −147.8R to +166.5R purely on fill assumptions — treat my net numbers as optimistic-middle estimates.
3. **Spread measured on one broker for 8 days.** TradeifyFX's actual spread profile is unknown; the $0.30–$0.80 sensitivity table brackets it, but measure your own before trading.
4. **No news-calendar filter, single data source, single symbol, no cross-validation** against Dukascopy/CME, and the swing daily series is mid-quote based.
5. **Selection bias exists:** I tested the pre-registered rules plus 7 ORB variants and 3 pullback variants — not a grid search, but the 3R-target pick benefits from hindsight. The coin-flip and random-minute baselines are the honest anchors: they show *how much* of the result is edge (+59R over coin-flip) vs structure.

---

## 6. Verdict

| Question | Answer from the data |
|---|---|
| Does the 09:30 ORB survive real TradeifyFX costs? | **Only with the ≥10× spread filter and a 2R–3R target.** Unfiltered it loses −21R to −47R. Filtered: +18R to +29R net over 16.4 months, max DD −3.4% to −3.6%, but 2025 alone was ~breakeven. |
| Is 09:30 special? | Moderately — it beat random-minute ranges with the same filter (−3.8R) and crushed coin-flip (−40.9R). Most of the edge is the filter + break-direction, not the clock. |
| Does monthly momentum beat buy-and-hold gold? | **No — not at retail swap rates.** 6m momentum: CAGR 7.3% vs 11.9%, but max DD −32.7% vs −44.6%. It's an insurance policy, not an alpha machine, on 2004–2026 data. |
| Does the EMA pullback swing work? | Modestly: +0.09 to +0.22R net per trade, positive across eras only with the EMA50 exit, CAGR <1% at 1% risk. Costs+swap eat ~59% of the gross edge. |
| Biggest cost? | **Swap for swing (≈2× all other costs on a 10-night hold); spread for intraday (≈19% of median 1R unfiltered).** |
| Best single configuration tested | **ORB 3R, range ≥10× spread, flat by 16:00, 0.5% risk** — PF 1.45, +29R net, DD −3.4%, margin ≤33% of equity at 1:15 — *if* your real spread is ≤$0.60 and you accept regime dependence. |

---

## 7. Win-rate optimization: reaching ≥40% win rate at fixed 1:3 RR

**Goal:** the base 3R configuration wins only 34.8% of trades at 1:3 RR. Question: can rule changes lift the win rate to ≥40% *without* loosening the 1:3 requirement? Method: loss-cluster diagnostics on the 92 base trades, then a structured search over fill-realistic entry types only, with a coin-flip control per variant and a 2025 (in-sample) / 2026 (out-of-sample) split.

**What the diagnostics showed (base 92 trades):**
- Break candle that *closes* beyond the level: **41.1% WR (n=56) vs 25.0% (n=36)** — momentum confirmation matters.
- Freak-large ranges vs ATR (top quartile): **26.1% WR**.
- Entries after 09:32 NY: **16.7% WR (n=6)** vs 36.0% for early entries.
- Direction, daily-trend alignment, overnight-gap alignment: **no consistent effect** (shorts actually outperformed longs even in a bull window).

**A discarded artefact (transparency):** the first search pass reported 45.8% WR for "enter at range level only when the crossing candle closes firmly beyond it" — but filling *at the level* while *knowing the close* is lookahead inside the candle. The fill-honest version (market entry at the confirming close) wins only **27.1–28.6%**. Rejected. All variants below can be executed exactly as specified in live trading.

### Fill-realistic variants tested (target = 3R in all, stop-first ties, same costs)

| Entry type | Rules | Trades | **WR** | WR 2025 / 2026 | Net R | PF | Coin-flip control |
|---|---|---|---|---|---|---|---|
| break_R100 (baseline) | stop order at level; stop = opposite range end | 108 | 36.1% | 30.8% / 39.1% | +39.9 | 1.54 | 25.8% WR, −7.0R |
| **break_R50** ★ | stop order at level; **stop = range midpoint** (R = ½ range) | 61 | **45.9%** | **41.7% / 48.6%** | **+41.5** | **1.89** | 26.6% WR, −6.8R |
| confirm_close | market entry at the close of first candle closing beyond level; stop = opposite range end | 91 | 28.6% | 21.2% / 32.8% | +8.0 | 1.25 | 24.4% WR, −9.9R |
| **confirm_cont** ★ | after a candle *closes* beyond level, stop order at that candle's extreme; stop = its opposite extreme (R = candle height); 30-min order lifetime | 85 | **42.4%** | **40.6% / 43.4%** | **+51.5** | **1.82** | 30.8% WR, **+11.2R** |
| confirm_retest | after close-confirm, limit at the level (retest); stop beyond retest extreme | 74 | 29.7% | 22.2% / 34.0% | +8.7 | 1.25 | 25.0% WR, −6.6R |

### The two winners in detail

**★ break_R50 — "half-range stop ORB" (cleanest ≥40% solution)**
1. 09:30 NY 1-min candle = range; require range ≥ 10 × spread; skip days where one candle breaks both sides.
2. 09:31–09:59: stop order at the range high (buy) and low (sell) as before — take the first break.
3. **Stop = the midpoint of the 09:30 range** (not the far end). Risk (R) = half the range height; **target = 3R** (= 1.5 × range height). RR is still 1:3.
4. Flat by 16:00; costs unchanged.

Result: **45.9% WR** (needs only 28.9% to break even with these costs) · +41.5R net · $10,000 → **$12,263 (+22.6%)**, max DD **−2.5%**, longest losing streak 4, 9 of 12 active months positive, worst month −3.8R. Coin-flip control wins only 26.6% — the +19-point WR gap is genuine edge, not geometry. Why it works: the target sits 1.5× range-height away instead of 3×, so ordinary continuation days reach it; the mid-range stop is close enough that cost (0.157R) stays manageable and losers stay small. Trade-off: you get stopped on retracements that the full-range stop would survive — hence fewer trades (61) and smaller R$ per trade.

**★ confirm_cont — "continuation entry" (higher total profit, honest caveat attached)**
1. Same range and ≥10× filter; skip both-break days.
2. Wait for the *first candle that closes beyond the level* (any amount). Immediately place a stop order at that candle's extreme (high +$0.05 for longs), stop-loss at the candle's opposite extreme, target = 3× that candle's height. Order lives 30 minutes; skip day if price breaks the opposite range side first or never triggers.

Result: **42.4% WR** (IS 40.6%, OOS 43.4%) · +51.5R net · $10,000 → **$12,876 (+28.8%)**, max DD −3.6%, streak 7. **Honest caveat:** its coin-flip control also wins 30.8% and earns +11.2R — tight-stop entries on strong candles have favorable geometry even with random direction. The strategy's *edge above that random baseline* is ≈ +40R and the WR gap is +11.6 points, but quote this variant's edge as "42.4% vs 30.8% random", not "42.4% vs 25%".

### What did NOT raise the win rate
Paying for confirmation (market entry at confirming close): 28.6%. Retest entries after confirmation: 29.7%. Daily-trend, overnight-gap, and day-of-week filters: no stable effect. Short-only: higher WR in this bull sample but pure regime-mining — rejected.

### Honest limits of this optimization
1. Two winners were selected from ~5 fill-realistic candidates (plus the earlier 72-cell grid) — some selection bias is unavoidable; expect live shrinkage, not a guaranteed 42–46%.
2. Same 16.4-month, bull-heavy sample; 61–85 trades each. IS/OOS both ≥40% is encouraging but 2025 has only 24–32 trades per variant.
3. Daily Sharpe 4.7–5.1 is a small-sample artefact — do not extrapolate.
4. No slippage, no news-day spreads, one broker's spread profile. The 15-minute news blackout and a real-spread check remain mandatory.
5. Scripts: `backtest/orb_optimize_v2.py`; trade logs `research/results/v2_trades_*.csv`; summary `research/results/v2_search.json`.

---

## 8. $5,000 account, 1% risk per trade: monthly outcome of the chosen strategy

**Chosen: `confirm_cont` (continuation entry, 42.4% WR at 1:3, +51.5R net).** Why it beats break_R50 for a $5k account: (1) its median risk unit is $7.42/oz vs $3.64 — half the position size, so it fits margin comfortably on **both** 1:15 evaluations and 1:5 live; (2) more trades (85 vs 61) makes the monthly average more reliable; (3) higher total R and higher average monthly R; (4) less sensitive to spread widening (cost is a smaller fraction of its larger R). break_R50 keeps the higher win rate (45.9%) but needs ~17 oz positions at $5k — 32 of its 61 trades hit the 1:15 margin cap and 60/61 are capped at 1:5, silently cutting its real risk to ~0.3%.

**Simulated outcome — $5,000 start, 1% risk/trade (~$50 initial), compounding, TradeifyFX costs, margin cap at broker leverage:**

| | 1:15 (evaluation / sim-funded) | 1:5 (live program) |
|---|---|---|
| Final equity after 16.4 months | **$8,083 (+61.7%)** | $6,541 (+30.8%) |
| **Average month — all 17 calendar months** (5 months had zero trades) | **+$181 (+3.6%)** | +$91 (+1.8%) |
| **Average month — active months only** (12) | **+$257 (+5.1%)** | +$128 (+2.6%) |
| Median active month | +$205 (+4.1%) | +$115 (+2.3%) |
| Best / worst active month | +$955 (+19%) / −$181 (−3.6%) | +$443 / −$118 |
| Positive active months | 10 / 12 | 9 / 12 |
| Trades per active month (avg) | ~7 | ~7 |
| Expectancy per trade (start equity) | ≈ +$30 | ≈ +$30 (risk-capped to ~0.6%) |
| Position size | ~10 oz median (max 21 late), margin ≤ ~89% of equity on 5 trades | ~6 oz median, margin-capped on 71/85 trades |

Monthly detail at 1:15 (all months, $ on $5,000): Jan–Feb 2025 $0 (no qualifying setups) · Mar +$140 · Apr +$303 · May −$181 · Jun +$146 · **Jul–Sep $0 (no trades — quiet regime)** · Oct +$146 · Nov +$9 · Dec +$301 · Jan 2026 −$61 · Feb +$578 · Mar +$265 · Apr +$483 · May 2026 +$955.

**The honest translation for planning:** on a 1:15 evaluation the realistic average is **+$180–260 per month**, but the distribution matters more than the average — five months in this sample produced *no trades at all* (the filter self-parks in quiet regimes), one active month lost money, and 40% of the entire profit came from Feb–May 2026's volatile bull leg. In a calm or falling market, expect months of $0, not months of +5%. Do not size up to "fix" that; the 1% risk cap is what makes the −3.6% worst month survivable. These figures assume the backtest's edge carries over — paper-trade 50–100 trades and expect shrinkage.

*Script: rerun with `backtest/orb_optimize_v2.py` trade logs + the sizing simulation in this section; trade-level log: `research/results/v2_trades_confirm_cont.csv`.*

---

## 9. Execution-time anatomy in Indian Standard Time (IST) — month-wise

**The clock anchor you must know as an Indian trader:** the strategy trades only around the **New York equity open (09:30 ET)**. India is 9½ hours ahead of New York during US summer time (EDT, roughly mid-March → early Nov) and 10½ hours ahead in winter (EST). So:

| Season | NY open 09:30 = | Entry window (09:31–09:40 ET) | Hard 16:00 ET exit |
|---|---|---|---|
| US summer time (mid-Mar → early Nov) | **19:00 IST** | **19:01–19:10 IST** | 01:30 IST (next day) |
| US winter time (early Nov → mid-Mar) | **20:00 IST** | **20:01–20:10 IST** | 02:30 IST (next day) |

The whole strategy lives in **~10 minutes around 19:00 or 20:00 IST**. Practical screen time: be watching from ~18:55 IST (summer) / 19:55 IST (winter); in the normal case you are done — in and out — within 30 minutes. The late-afternoon 16:00 ET hard exit lands at 01:30/02:30 IST, but in this 16.4-month sample **not a single trade ever needed it**.

### When the 85 trades actually fired (chosen strategy: confirm_cont)

| Entry bucket (IST) | Trades | Wins | Net R | Note |
|---|---|---|---|---|
| 19:00–19:05 | 28 | 13 | +21.1R | summer-time months |
| 19:05–19:10 | 13 | 6 | +9.9R | |
| 19:10–19:15 | 3 | 2 | +4.6R | latest summer entry |
| 20:00–20:05 | 35 | 14 | +18.3R | winter-time months |
| 20:05–20:10 | 6 | 1 | −2.4R | latest winter entry |

- **Median entry: 3 minutes after the NY open** (19:03 IST summer / 20:03 IST winter). 75% of entries fire within 4 minutes of the open; the single latest entry was +10 min (19:13/20:13 IST).
- **Exits:** median hold **6 minutes** → typical exit ~19:10/20:10 IST. All 85 trades closed between ~19:05 and 21:45 IST; none ran to the time-out.
- **Day of week (trades):** Tue 21 · Fri 18 · Wed 17 · Mon 15 · Thu 14 — no meaningful skew.

### Month-wise proper data (confirm_cont, $5k sim basis in brackets)

| Month | Trades | Wins (WR) | Net R | Entry window IST | Median hold | Worst/best trade day |
|---|---|---|---|---|---|---|
| Jan 2025 | 0 | — | 0 | (no qualifying days) | — | — |
| Feb 2025 | 0 | — | 0 | (no qualifying days) | — | — |
| Mar 2025 | 1 | 1 (100%) | +2.8R | 19:03 | 11 min | — |
| Apr 2025 | 2 | 2 (100%) | +5.8R | 19:04–19:05 | 6.5 min | — |
| May 2025 | 3 | 0 (0%) | −3.4R | 19:03–19:05 | 5 min | −$181 month |
| Jun 2025 | 1 | 1 (100%) | +2.8R | 19:11 | 6 min | — |
| Jul 2025 | 0 | — | 0 | (no qualifying days) | — | — |
| Aug 2025 | 0 | — | 0 | (no qualifying days) | — | — |
| Sep 2025 | 0 | — | 0 | (no qualifying days) | — | — |
| Oct 2025 | 12 | 4 (33%) | +2.9R | 19:03–19:08 | 4 min | — |
| Nov 2025 | 7 | 2 (29%) | +0.3R | 20:03–20:06 (DST shift) | 11 min | — |
| Dec 2025 | 6 | 3 (50%) | +5.4R | 20:03–20:05 | 7 min | — |
| Jan 2026 | 12 | 3 (25%) | −0.9R | 20:03–20:06 | 4 min | −$61 month |
| Feb 2026 | 13 | 6 (46%) | +10.1R | 20:03–20:08 | 5 min | — |
| Mar 2026 | 14 | 5 (36%) | +5.1R | 19:03–20:03 (DST shift) | 6.5 min | — |
| Apr 2026 | 8 | 4 (50%) | +7.2R | 19:03–19:11 | 5.5 min | — |
| May 2026 | 6 | 5 (83%) | +13.2R | 19:03–19:06 | 16 min | +$955 month |

**How many trades, in plain numbers:** 85 entries in 16.4 months = **~5 per calendar month**, ~7 in an active month, zero in five quiet months; each trade occupies at most ~40 minutes of your day, effectively a 10-minute window right at 19:00/20:00 IST. The (backup) break_R50 variant is even tighter: 60 of its 61 entries fired in the 19:00–19:05 / 20:00–20:05 IST buckets, median hold 4 minutes.

**Two things worth internalizing:** (1) the November and March months straddle the US DST shift — your alarm moves from 19:00 to 20:00 IST (Nov) and back (Mar); (2) the entry cluster is so tight because the rule *requires* the first close-confirm within 30 minutes and then a fast trigger — slow, drifting setups are skipped by design, which is exactly where its 42% WR comes from.

*Trade-level execution log with IST entry/exit columns: `research/results/confirm_cont_execution_times_ist.csv` (and `break_R50_execution_times_ist.csv`).*

---

## 10. Same strategy on US Tech 100 and BTC/ETH — it does not transfer

**Test:** identical confirm_cont rules (09:30 NY 1-min range, ≥10× spread filter, close-confirm, stop order at candle extreme, stop = opposite extreme, target 3R, 30-min order life, flat 16:00 NY, stop-first ties) on independent real data: **NAS100** CFD 1-min bars 2025-01→2026-05 (HistData/Dukascopy build, NY-time, measured spreads 1.15 pts 2025 / 0.96 pts 2026 ≈ 1bp) and **BTC/ETH** Bitfinex 1-min candles 2017–2019 (UTC→NY conversion, weekdays only; exchange-grade 0.02% spread and retail-CFD 0.15% scenarios; $6 RT commission per 1.0 coin).

| Instrument / window | Trades | **WR at 1:3** | Net R | PF | Coin-flip control | Verdict |
|---|---|---|---|---|---|---|
| **Gold** 2025–26 (chosen) | 85 | **42.4%** | +51.5 | 1.82 | 30.8% WR, +11.2R | ✅ real edge |
| **NAS100** 2025–26 | 227 (14/mo) | **32.2%** (2025: 32.5%, 2026: 31.3%) | +51.3 spread-only | 1.35 | **28.9% WR, +13.4R** | ⚠️ weak |
| NAS100 with $6/lot commission | 227 | 32.2% | **+7.2** | 1.10 | — | ❌ dead |
| **BTC** 2017 / 2018 / 2019 | 93 | **25.8%** (21.1 / 29.4 / 28.6) | **−39.1** | 0.58 | 27.1% WR | ❌ no edge |
| **ETH** 2017–19 | 62 | **22.6%** (below random) | **−142.7** | 0.06 | 24.7% WR | ❌ no edge |
| BTC/ETH at retail CFD spread (0.15%) | **0 / 1 trades in 3 years** | — | — | — | — | ❌ untradeable |

**NAS100 details:** costs are trivial (spread ≈ 0.03R; 09:30 candle 30–60 pts vs 1.15 pt spread) so the ≥10× filter passes almost every day — hence 227 trades and ~14/month. Entry times identical to gold: median 3 minutes after the NY open (**19:03 IST summer / 20:03 IST winter**; 177/227 entries in 09:30–09:35 NY). But the win rate sits only ~3 points above its coin-flip control — and that control itself earns money on tight-stop geometry. Monthly profile is erratic (monthly WR 10%–55%, 10/17 months positive). At TradeifyFX's metals-style $6/lot commission the system earns +7R in 16 months — nothing.

**Crypto:** the strategy has no edge at exchange-grade costs and becomes literally untradeable at retail CFD costs (a 0.15% spread means the ≥10× filter demands a 1.5%-of-price one-minute candle — essentially never happens). ETH is worst because its risk unit ($3.5) is smaller than the commission ($6 RT): each trade starts 1.7R underwater.

**Why (the honest structural explanation):** the 09:30 NY-open effect is an *opening-auction microstructure* phenomenon — market makers unwinding the equity opening imbalance into the first minutes. Gold CFDs inherit it from COMEX futures. NAS100 has the same auction but it is the most heavily arbitraged auction on earth, so the edge is mostly competed away. Crypto has **no 09:30 auction at all** (its real volume pulses are the 00:00 UTC daily open and the US afternoon), so there is nothing for this rule to capture. **The strategy is instrument-specific, not universal** — gold is the instrument where the effect survives retail costs.

*Trade logs: `research/results/nas100_confirmcont_trades.csv`, `btc_confirmcont_exchange2bps_trades.csv`, `eth_confirmcont_exchange2bps_trades.csv`; summary `research/results/cross_asset_summary.json`; script `backtest/cross_asset_orb.py`.*
