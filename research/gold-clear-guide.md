# Gold Trading, Explained Plainly
### What the research says about swing vs intraday gold (XAU/USD), in plain language

*No jargon first, numbers second. All results are from backtests — not live money.*

---

## 1. The one idea that explains everything

Gold has **no interest rate, no dividend, no cash flow**. You only make money if the price moves. Meanwhile, every time you trade you pay a **spread** (the gap between the buy and sell price), and if you hold overnight you pay or receive **swap/financing**.

So the entire question is:

> **Is the price move I expect bigger than the cost of entering, exiting, and holding?**

That single ratio decides whether a gold strategy survives. It is why **swing trading (days–weeks) has real research support and 1-minute trading mostly does not.**

### The cost math (this is the whole story)

| | 1-minute gold trade | Daily swing gold trade |
|---|---|---|
| Typical stop distance | ~$5 per oz | ~$145 per oz (median since 2024) |
| Typical NY-open spread | $0.61 per oz | $0.61 per oz |
| **Spread as % of what you risk** | **~12%** | **~0.4%** |

The *same* $0.61 spread is **30 times more expensive** on a 1-minute trade than on a swing trade, because it is measured against the size of your stop.

Now add the real numbers from an honest 10-year audit of a 1-minute gold opening-range breakout:
- 2,773 trades, **+258.9R gross** over 10.7 years ≈ **+0.093R per trade** (1R = the amount you risked; +0.093R means +$9.30 per $100 risked).
- In the most recent 12 months: **+41.9R gross → +9.1R after the $0.61 spread**, i.e. **+0.035R per trade** (+$3.50 per $100 risked) — *before* commission and slippage.

That is a real edge, but it is razor thin. One bad fill, a slightly wider spread, or a news spike wipes it out.

---

## 2. What "swing" and "intraday" actually mean

| | Swing | Intraday (day trading) |
|---|---|---|
| Holding time | 2 days to several months | Seconds to a few hours, flat by close |
| Charts used | Daily / weekly | 1-min / 5-min / 15-min / 1-hour |
| What you're betting on | Gold's big trend or a multi-week reversal | A small move in the next few minutes/hours |
| Number of trades | ~5–50 per year | Hundreds to thousands per year |
| Costs | Small relative to move | Dominant |
| Academic support | **Yes — dozens of papers** | **Weak — mostly cost ruins it** |

Think of it like this: **swing = surfing a tide; intraday = trying to catch each ripple.** The tide is easier to measure and cheaper to ride.

---

## 3. Gold swing strategies — what actually holds up

### A. Trend following (the strongest evidence)

**Rule in plain English:** If gold is in an uptrend (e.g. above its 12-month average or 24-month momentum is positive), be long. If it's in a downtrend, be in cash (or short). Rebalance monthly, not daily.

**Why it works for gold:** Gold spends long stretches in big multi-year bull and bear markets. Trend following lets you sit out the bear markets instead of bleeding slowly. It does *not* need to predict news — it just reacts to the current direction.

**Numbers from the research:**
- A 1880–2016 study of 67 markets including gold and FX, blending 1-, 3- and 12-month trends: **18.0% gross / 7.3% per year after costs and 2%/20% fees, Sharpe 0.76, max drawdown ~50%ish over 130 years**, positive in every decade. (Sharpe 0.76 ≈ "decent, not spectacular"; for reference the S&P 500 is ~0.5–0.7 over long periods.)
- Gold-only study (1990–2015, 4,128 rules tested, 0.2% friction, strict anti-data-snooping test): **only 1–3 rules survived**, led by **24-month momentum: 0.53–0.61% per month** vs **0.31%/month for simply buying and holding gold** (and 0.07% for gold futures). Few trades, long flat periods.
- More sophisticated version (fitting a *linear trend slope* rather than just checking "up or down") on gold and EUR/USD 30-min data: **28.36% per year, Sharpe 1.18** vs 15.97% / 1.00 for simple sign — and **half the trading**, so lower costs. Importantly, that paper finds trend works **monthly > weekly > daily**, and daily shows *reversal* instead. That is direct evidence that shrinking gold trend following to intraday destroys it.

**Downside you must accept:** trend following has long losing stretches (gold whipsaws sideways for years). The 2015–2023 period was brutal for gold trend systems; 2024–2026 has been excellent. One regime is not proof.

### B. Pullback swing (the "buy the dip in an uptrend" rule)

**Rule in plain English:** Only look for buys when the daily trend is up (50-day EMA above 200-day EMA and price above both). Wait for price to dip to the 21-day EMA, then buy when it closes above the previous day's high. Put the stop below the dip; target 2× the stop distance (2R).

**Honest full-trade audit (2005–Nov 2026, 96 trades):**
- 44 of 96 trades (**46%**) reached the 2R target → about **+0.38R per trade gross** (roughly +$38 per $100 risked).
- **2005–2014: +0.60R** (47 trades) · **2015–2023: 0.00R** (36 trades) · **2024–2026: +0.62R** (13 trades).
- Median holding time 7.5 days; there was a **~10-year stretch with no new equity high** (Jul 2015 – Mar 2025) and two runs of 7 consecutive losses.

**Translation:** a real, positive edge, but you need the patience to survive ~9 flat years, and costs/swap are *not* included in those R numbers.

### C. Gold–silver relative value (pairs swing)

**Rule in plain English:** Gold and silver usually move together. When the gold/silver ratio gets unusually high (silver cheap relative to gold) and starts turning, buy silver (or sell the ratio) with a 7-year *rolling* average and z-score > 1.25, plus a 2% reversal confirmation. Hold ~15 trading days.

**Results (2000–2026, 47 trades):** **Sharpe 1.63** [95% CI 0.83–2.57], **max drawdown 14.8%**, 10 bps/side costs (still Sharpe 1.26 at 50 bps/side). Rolling windows beat expanding windows by ~0.6 Sharpe; 5 of 6 macro filters *failed* to improve it. A related cointegration + Kalman hedge + ML regime study (2023–25 out-of-sample) reported **11.2% annual return, Sharpe 0.71, max drawdown −8.6%, win rate 62.4%, profit factor 1.54**.

**Why it's attractive:** fewer trades, days-to-weeks holds, so costs barely matter. **Warning:** both studies are preprints/working papers, not refereed journal articles, and relative-value trades can diverge further before reverting.

---

## 4. Gold intraday — what works, what fails

### The only intraday idea with a genuine explanation: opening-range / momentum continuation

**Why there is any edge at all:** Academic studies on FX tick data and US stocks show the **first 30 minutes' direction tends to continue into the last 30 minutes**. The explanation is not magic — market makers who hold inventory overnight dislike risk and unwind it in a consistent direction, and that flow persists for hours. It's stronger on volatile, high-volume, news-heavy days.

**Translated to gold (1-min NY opening-range breakout, 2016–2026):**
- Mark the high/low of the first minute after the NY open (09:30). Buy the first break above / sell the first break below between 09:31 and 09:59. Stop at the opposite side, target 2R, flat by 16:00 NY.
- **2,773 trades · 36.5% hit 2R · +258.9R gross (+0.093R/trade)**; profitable in 10 of 11 years, and in both the 2016–20 and 2021–26 halves.
- **Crucial caveat:** a *random* minute instead of 09:30 earned +215.1R, so **09:30 itself is not special** — the edge is "breakout of a short range with a 2R target in trending gold," not a magic time of day. Random coin-flip direction lost −87.2R.
- **The killer:** in the last 12 months the same rule made +41.9R gross, but the measured $0.61 spread cost 32.8R → **+9.1R net** (~+0.035R/trade), before commission/slippage.

**Verdict:** real but fragile. Viable only with tight broker spreads, liquid NY hours, volatility-scaled size, and honest execution. Expect a small edge, not a money printer.

### What fails on intraday gold (all documented)

| Rule | What happened |
|---|---|
| H1 inside-bar breakout (2016–26, 593 trades) | **−16.6R**; a random candle with the same stop/target made **+5.7R** → no edge |
| London breakout on gold (2020–25, 1,115–1,037 trades) | **+2.2% (5m) / −9.6% (15m)** with **−42.9% / −39.9% max drawdown**; trading costs $2,615–$3,174 |
| 124 published gold strategies stress-tested | **1 of 126 passed all tests**; 87 profitable gross → 66 after costs; **all 16 strategies with >1,800 trades lost**; only 5 of 123 survived removing their 3 best trades |
| 5-min MA crossovers (66,297 parameter sets on gold/silver) | Standard 1-50/100/150/200 settings **lost**; the few winners need long lookbacks and results are **gross of costs** |
| EWMA 50/200 crossover, held out 2015–2026 | **Sharpe 0.07** [−0.46, 0.62], DD −57%; simply **buying and holding gold: Sharpe 0.55** |
| Ichimoku on 1-min gold & silver, $12/trade (8 quarters) | Profitable in **8 of 12 quarters**, but three fat-tail losing quarters → **−$167,500 cumulative** |
| ML / LSTM / XGBoost to "predict" gold direction | Out-of-fold **AUC ≈ 0.53** (barely better than a coin flip); every ML gate made the classical strategy worse; Deep Momentum Network mean fold Sharpe **−0.66** |

---

## 5. Gold's hidden traps that backtests often skip

1. **Overnight swap / financing.** Gold pays no interest, so carrying a position costs money (or, in futures, there's roll/contango). On a swing trade at 6% illustrative financing, that's **0.03–0.44R** — enough to erase a thin edge. Intraday traders flat by the close avoid this.
2. **Stops are now physically huge.** Median daily swing stop is **$145.60 per oz** since 2024. On a $10,000 account risking 1% ($100), the smallest standard lot (0.01 lot = 1 oz) risks $145.60 = **1.46%**, so you need ~**$14,560** just to take that minimum size at 1% risk. Small accounts are forced to over-risk or skip trades.
3. **News gaps & stop slippage.** CPI, NFP, FOMC and weekend gaps jump straight through stops. On a comparable futures intraday study, **one index point of stop-fill slippage destroyed 22% of the edge**.
4. **Regime swings.** Gold can be flat for 9 years (2015–23) and then trend hard (2024–26). A rule tuned on one regime usually fails in the next.
5. **Spread varies by hour.** NY open is tight (~$0.61); Asian/rollover hours and news are much wider. A backtest using one constant spread flatters you.
6. **"High win rate" is a trap.** 5 of 6 gold strategies with ≥60% win rate lost money in the 124-strategy audit — they cut winners short and let losers run. One 1-min gold study had 88.8% win rate and only 1.98 profit factor (unreplicated).

---

## 6. Jargon decoder (30 seconds)

| Term | Meaning |
|---|---|
| **R / R-multiple** | 1R = the amount you risked on the trade. +2R = you made twice your risk; +0.093R = 9.3% of your risk. |
| **Spread** | Buy price minus sell price. You pay it every round trip. Your enemy on short timeframes. |
| **Swap / roll** | Overnight financing cost (or futures roll cost). Your enemy on swing trades. |
| **Sharpe ratio** | Return per unit of ups-and-downs. **0.4–0.8 is a good realistic long-run strategy**; >2 in a short gold backtest is usually a data artefact. |
| **Max drawdown** | Biggest peak-to-trough loss. More important than return for survival. |
| **Win rate** | % of winning trades — meaningless without average win/loss size. |
| **Profit factor** | Total wins ÷ total losses. >1 profitable, >1.5 decent, <1 losing. |
| **Expectancy** | Average R per trade. +0.03R is thin; +0.2R is strong. |
| **Data snooping / SPA** | Testing thousands of rules guarantees "winners" by luck. Proper papers correct for how many rules they tried. |
| **Walk-forward / out-of-sample** | Tune on old data, then test on data never seen. Without this, a backtest proves little. |

---

## 7. If you actually want to trade gold — the honest menu

| Option | What to do | Realistic expectation |
|---|---|---|
| **1. Slow swing / trend following (best supported)** | Daily or weekly charts. Long only when gold is above its long-term trend (e.g. 12–24 month momentum); sit in cash otherwise. Risk 0.5–1% per trade. Rebalance monthly. Diversify across commodities/FX rather than gold alone. | Net Sharpe ~0.4–0.8, long flat/boring periods, multi-year drawdowns. Beats buy-and-hold mainly by avoiding gold bear markets. |
| **2. Pullback swing** | Trend filter + EMA21 dip + 2R target, as in §3B. Skip trading duringCPI/NFP/FOMC. Include swap and gap risk in your math. | ~+0.38R/trade gross historically, ~96 trades in 21 years — i.e. ~5/year, with a 9-year flat stretch. |
| **3. Gold–silver ratio swing** | Rolling z-score mean reversion, days-to-weeks holds, tiny spread drag. | Sharpe ~0.7–1.6 in working papers; unreplicated, so size conservatively. |
| **4. Intraday NY opening-range breakout** | 1-min or 5-min, NY open only, 2R target, volatility-based sizing, flat by close. Tight-spread broker. Backtest with stop-first / gap-through fills and real spread. Paper-trade 6 months. | +0.03–0.09R/trade in the honest audit; fragile to costs and slippage. Only for someone with execution discipline. |
| **Avoid** | 1–5 min MA/RSI crossovers, "London breakout" lore, high-win-rate systems, >1,000 trades/year, parameter-optimised rules without out-of-sample tests, ML prediction of gold direction. | Negative after costs in the audits. |

**The single most useful test before trusting any gold strategy:** divide the typical spread by the typical stop distance. If that number is above ~2–3%, the strategy needs a very large edge to survive. At 1-minute horizons on gold it is ~12%; on daily swings it is ~0.4%. That one number explains most of the research.

---

*Research summary, not investment advice. Every figure above comes from a published paper, preprint, or public full-trade audit linked in `research/gold-fx-strategy-publications.md`.*
