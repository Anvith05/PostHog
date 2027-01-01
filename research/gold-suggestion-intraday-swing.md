# My Suggestion: Gold Intraday + Gold Swing
### One concrete, rules-based setup for each timeframe, built from the best evidence

*Research-based suggestion, not investment advice. Every rule below comes from a published study or a full-trade audit; the combination and filters are my synthesis and are not themselves backtested as one system.*

---

## At a glance

| | **Intraday** | **Swing** |
|---|---|---|
| **Pick** | NY 09:30 1-minute Opening Range Breakout, 2–3R | 12-month momentum trend filter, monthly rebalance (primary) + daily pullback entry (optional, for more trades) |
| **Horizon** | 3 minutes median, flat by 16:00 NY | Days to months; check monthly (core) / daily (pullback) |
| **Trades/yr** | ~250 before filter, ~100–150 after spread filter | ~1–6 (core) / ~5 (pullback) |
| **Evidence** | 2,773 trades 2016–26, 10/11 years positive, OOS +96.7R, beats coin flip 400/400 | Peer-reviewed (IRFA 2020), survives strict SPA data-snooping test, net of 0.2% friction |
| **Net edge** | +0.035R/trade in last 12m after spread (before commission/slippage) | 0.53–0.61%/month vs 0.31% buy-and-hold; long-term trend portfolios Sharpe ~0.4–0.8 net |
| **Main risk** | Spread and slippage kill it | Years of sideways chop and multi-year drawdowns |

---

## 1. Intraday suggestion: NY 09:30 ORB + cost filter

### Rules
1. **XAU/USD, 1-minute chart, New York time.** Trade only weekdays, 09:31–09:59 NY, flat by 16:00.
2. **09:30 candle = your range.** High minus low = **1R**.
3. **Cost filter (my addition, from the audit's own suggestion):** skip the day unless **range ≥ 10 × your broker's spread**. With a $0.61 spread, that means range ≥ **$6.10**. Expect to skip roughly half or more of days — that's intentional.
4. **News blackout:** no entries within ~15 minutes of CPI, NFP, FOMC, or Fed speakers.
5. **First break only:** first candle through the high → buy at high; first through the low → sell at low. One trade/day. If one candle breaks both sides, skip/count −1R.
6. **Stop** = opposite end of the range. **Target** = **2R** (or 3R; 3R made the most gross and pays the spread on the same number of trades).
7. **Conservative tie rule:** if a candle hits both stop and target, assume the **stop** filled first. Backtest with gap-through fills at the open.
8. **Size:** risk **0.5% of equity** per trade. `oz = (equity × 0.005) / (range in $/oz)`. Example: $10,000 equity, $6 range → $50 risk ÷ $6 = **8.3 oz (0.08 lot)**.

### Why this exact setup
- **+258.9R gross / 2,773 trades** (2016–Sep 2026), **+162.2R in-sample, +96.7R out-of-sample**, **10/11 years positive**, both longs (+96.6R) and shorts (+162.3R) profitable.
- **Direction is real:** same entries with coin-flip direction = **−87.2R**; the strategy beat it in **100% of 400 runs**.
- **Not a single-parameter fluke:** 1:1 (+152.3R), 2:1 (+258.9R), 3:1 (+277.9R) all positive in both halves.
- **09:30 isn't magic** (random-minute average +215.1R), so don't pay up for a "special opening minute" — the edge is range-break continuation plus a 2–3R payoff.

### What you must accept
- Last 12 months: **+41.9R gross − 32.8R spread ($0.61) = +9.1R net** → **+0.035R/trade** before commission and slippage. Earlier years' median range was only **$1.13**, so a $0.61 spread would have eaten ~54% of 1R; those earlier spreads were never measured. **Treat +258.9R as an upper bound, not an achievable net.**
- If your account's gold spread at the NY open is **> $0.61–$0.80**, or your broker adds high per-trade commissions, this strategy probably does not work. Check your actual spread first.
- **Paper-trade 100 trades** with real-time spreads. If your average is below **+0.02R net**, stop.

---

## 2. Swing suggestion: let the long-term trend decide

### Primary (highest confidence, simplest): 12-month momentum
1. **Once a month** (first trading day), compute gold's trailing **12-month total return** (spot or GC futures).
2. **If positive → hold gold.** **If negative → sit in cash (T-bills / money market).** No shorting needed for a retail gold account.
3. **Size:** 0.5–1% risk per trade for a *stop-based* version, or a fixed 25–50% portfolio allocation for the simple cash/gold switch. Use a 3× ATR or 15–20% trailing stop if you want a defined loss.
4. **Costs:** ~1–4 trades/year, so spread and swap are negligible (0.2% friction is already in the published results).

**Why this is my swing pick:** it's the only gold timing rule that survived Bartsch, Baur, Dichtl & Drobetz's (*IRFA* 2020) strict Hansen SPA multiple-testing correction across 4,128 tested rules: **0.53–0.61%/month net vs 0.31%/month for buy-and-hold** (~6–7%/yr excess), with almost no trading. Broader trend-following portfolios including gold earned **7.3%/yr after costs and 2/20 fees, Sharpe 0.76** over 1880–2016. That is durable, boring, and cheap.

**What you must accept:** it will underperform buy-and-hold during choppy or steadily rising markets, and gold can go sideways for years. It earns its keep by getting you out of gold's long bear markets.

### Optional active version (if ~5 trades/year feels too slow): daily pullback swing
From the 2005–2026 full-trade audit:
1. **Trend filter:** daily EMA50 > EMA200 AND close > EMA50. If not, no trades.
2. **Setup:** first pullback to EMA21, then enter when price closes above the previous day's high within 5 trading days.
3. **Stop** below the pullback −0.4 × ATR14; **target 2R** (or exit when daily close drops below EMA50).
4. **Size:** risk 0.5–1% per trade: `oz = (equity × 0.01) / (stop distance in $/oz)`. With today's median **$145.60** stop, 1% risk on $10,000 ($100) = 0.69 oz — below the 0.01 lot (1 oz) minimum, so you need **~$14,560 equity** to risk 1% on the smallest lot, or accept 1.46% risk on $10,000.
5. **Costs:** include **swap** (0.03–0.44R at 6% illustrative financing), weekend gaps, and CPI/NFP/FOMC risk. Skip entries right before major releases.

**Documented results:** 96 trades over 21 years, 46% reached 2R, **~+0.38R/trade gross** [2 SE ≈ +0.07 to +0.68]; 2005–14 +0.60R, **2015–23 exactly 0.00R (36 trades)**, 2024–26 +0.62R; median hold 7.5 days; ~10 years with no new equity high and two runs of 7 straight losses. Costs not included in these R figures.

---

## 3. How to run both without fooling yourself

- **Separate capital and rules.** Swing is the core (low cost, robust); intraday is a small, strictly capped experiment. Don't let an intraday drawdown force you to abandon the swing system.
- **Verify your broker's real costs before anything:** median NY-open XAU/USD spread, commission per lot per side, swap for holding gold overnight, and minimum lot size. Plug those exact numbers into the backtest.
- **Use conservative execution:** stop-first on same-candle touches, fills at candle open on gaps, no optimistic intrabar order resolution. On the EUR/USD London breakout, that single assumption flipped −147.8R into +166.5R.
- **Baseline everything** against (a) buy-and-hold gold, (b) random entries, (c) coin-flip direction. If your rule doesn't beat those after costs, it's not a strategy.
- **Diversify if you can:** the strongest published results come from *baskets* of trend-following markets (gold + silver + commodities + FX), not gold alone. A single market gives you gold's regime risk on top of the strategy's.

**Expectations to hold in your head:** intraday ≈ **+0.03–0.09R/trade** net with high execution skill; swing ≈ **0.4–0.8 Sharpe** over a full cycle with multi-year flat periods. Anything promising Sharpe > 2 on short gold data is almost certainly an artefact.
