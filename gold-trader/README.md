# Gold ORB Monitor — XAU/USD NY-09:30 Strategy (end-to-end signal website)

A complete, self-contained systematic-trading monitor for the strategy validated in
`../research/backtest-analysis-tradeifyfx.md` (Section 7: "confirm_cont" — **42.4% win rate at fixed 1:3 RR,
+51.5R net, PF 1.82** on real FTMO 1-minute data with TradeifyFX costs).

The engine runs **in the background inside the server process** — signals are generated 24/7 whether or
not the website is open. Every signal is stored in SQLite and pushed to Telegram the moment you add a bot token.

---

## 1. The exact strategy rules (codified in `engine/strategy.py`)

All times are **New York** (= **19:00/20:00 IST** in US summer/winter — the code handles DST automatically):

| # | Rule |
|---|---|
| 1 | Instrument: XAU/USD spot (CFD), 1-minute candles |
| 2 | **Range** = the 09:30 candle. Height H = high − low |
| 3 | **Filter:** skip the day unless H ≥ 10 × broker spread (default spread $0.45 → H ≥ $4.50) |
| 4 | Skip the day if the first candle after 09:30 breaks **both** sides |
| 5 | **Confirm:** 09:31–09:59, first candle that *closes* beyond the range high (long) or low (short) |
| 6 | **Order:** buy-stop at that candle's high +$0.05 (sell-stop at low −$0.05); valid min(30 min, until 09:59) |
| 7 | **Stop:** that candle's opposite extreme ∓$0.05; R = risk unit; skip if R < 0.3 × H (noise) |
| 8 | **Target:** entry + 3R (**fixed 1:3**) |
| 9 | Cancel the order if the opposite range side breaks before the fill |
| 10 | Fill at the stop price (or at open if gapped through) |
| 11 | Exit: **stop-first** on same-candle touches; hard flat 16:00 NY (01:30/02:30 IST) |
| 12 | Costs: spread + $0.06/oz commission ($3/lot/side TradeifyFX) once per round trip |
| 13 | **Sizing:** 1% of equity / R → oz; min 1 oz (0.01 lot); margin capped at 90% of equity @ 1:15 |
| 14 | News discipline: skip CPI/NFP/FOMC days (operator rule; window already avoids 08:30/10:00 data) |

**Backtest evidence:** 85 trades · 42.4% WR (2025: 40.6%, 2026: 43.4%) · +51.5R net · PF 1.82 ·
$5,000 @ 1% → **+61.7% in 16.4 months** (~+$181/month incl. no-trade months). Coin-flip control: 30.8% WR. Breakeven: ~27% WR.

## 2. Architecture

```
gold-trader/
├── engine/
│   ├── strategy.py   # pure rule engine (exact backtest logic, replay-safe)
│   ├── feeds.py      # data feeds: binance | dukascopy | goldapi | yahoo | replay
│   ├── monitor.py    # background thread: polls feed → evaluates → stores → notifies
│   ├── store.py      # SQLite (events/trades) + Telegram notifier
│   └── config rules  # all in StrategyConfig (spread, risk, equity, RR…)
├── server.py         # FastAPI: /api/state /api/candles /api/trades + static site
├── run.py            # uvicorn entry (0.0.0.0:8000)
├── static/           # dashboard (vanilla JS, no build step)
└── data/trader.db    # auto-created SQLite
```

## 3. Run it

```bash
pip install fastapi uvicorn pandas
python run.py                     # http://localhost:8000
```

### Run in the background (server keeps trading with the site closed)

```bash
# quick & dirty
nohup python run.py > gold.log 2>&1 &

# proper (Linux VPS / home machine): systemd unit
sudo tee /etc/systemd/system/gold-orb.service <<'EOF'
[Unit]
Description=Gold ORB Monitor
After=network-online.target
[Service]
WorkingDirectory=/opt/gold-trader
Environment=GOLD_FEED=binance
Environment=GOLD_TELEGRAM_TOKEN=xxx
Environment=GOLD_TELEGRAM_CHAT_ID=xxx
ExecStart=/usr/bin/python3 /opt/gold-trader/run.py
Restart=always
[Install]
WantedBy=multi-user.target
EOF
sudo systemctl enable --now gold-orb
```

Free always-on hosts that support long-running processes: **Railway / Render (worker)**, **Fly.io**,
any cheap VPS. (Pure Vercel serverless cannot host the poller — use Railway/Fly/VPS, or a Vercel
cron + Supabase lite version later.)

## 4. Live data feeds — free, no lag options (env `GOLD_FEED`)

| `GOLD_FEED=` | Source | Latency | Key needed | Notes |
|---|---|---|---|---|
| `binance` | Binance **PAXG/USDT** 1-min klines | **~real-time, 24/7** | none | PAXG = 1 troy oz gold token, tracks spot within ~0.05%; best free live option (works weekends) |
| `dukascopy` | Dukascopy freeserv XAU/USD 1-min | seconds | none | public widget endpoint, best-effort (can change) |
| `goldapi` | api.gold-api.com spot | ~1 min | none | candles built locally from polls |
| `yahoo` | COMEX **GC=F** futures 1-min | ~1 min | none | futures basis vs spot |
| `replay` | **Real 2026 FTMO minute data**, accelerated clock | demo | none | default in sandbox previews; full pipeline, virtual days |

Honesty note: **no free feed gives zero-lag XAU/USD ticks** (that needs a paid broker/ECN feed). Free
real-time-ish options are the ones above; 1-second-to-1-minute delay is irrelevant for this strategy —
it holds positions ~5–15 minutes off 1-minute candles. Historical data (exact backtest reproduction):
HistData, Dukascopy tick archives, and the `Darthh/Nasdaq-QQQ-Options-Data`-style repos on GitHub.

### Environment variables

| Var | Default | Meaning |
|---|---|---|
| `GOLD_FEED` | `replay` | `binance` \| `dukascopy` \| `goldapi` \| `yahoo` \| `replay` |
| `GOLD_POLL_SECONDS` | `4` | feed poll interval in live mode |
| `GOLD_REPLAY_SPEED` | `240` | replay clock × speed (240 → full trading day ≈ 2 real minutes) |
| `GOLD_TELEGRAM_TOKEN` | — | BotFather token → Telegram push **ON** |
| `GOLD_TELEGRAM_CHAT_ID` | — | your chat id |
| `GOLD_DB` | `data/trader.db` | SQLite path |

## 5. Telegram connection (5 minutes, when you're ready)

1. In Telegram, open **@BotFather** → `/newbot` → copy the **token**.
2. Message your new bot once (any text), then open
   `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `message.chat.id`.
3. Set `GOLD_TELEGRAM_TOKEN` and `GOLD_TELEGRAM_CHAT_ID` (env or systemd unit) and restart.
   The dashboard shows **Telegram: connected**. You'll receive:
   `📏 range set` → `🟢/🔴 GOLD BUY/SELL SIGNAL (entry/SL/TP/size)` → `⚡ FILLED` → `✅ EXIT +P/L`.

## 6. API (for your own bots/dashboards)

| Endpoint | Returns |
|---|---|
| `GET /api/state` | full snapshot: clocks, state, range, order, position, equity, events, config |
| `GET /api/candles?n=90` | last n 1-min candles (NY minutes) |
| `GET /api/trades` | paper-trade history + stats |
| `POST /api/config?spread=0.45&risk_pct=0.01&equity=5000` | live strategy config update |
| `GET /api/notifier` | Telegram status + last messages |

**Paper execution only.** The monitor simulates fills with the same conservative assumptions as the
backtest (stop-first, spread charged once). Connect a real TradeifyFX account only after 50–100
paper signals match expectations, and expect live results below backtest. Research summary — not investment advice.

## 7. Deployed (Supabase engine + Vercel dashboard)

The app runs 24/7 without any server of your own:

- **Engine** — Supabase Edge Function `gold-orb-tick` (source: `supabase/functions/gold-orb-tick/index.ts`)
  in project `kindbridge` (`zvuxhjjmrqwiofenblzp.supabase.co`). It is the exact `confirm_cont`
  engine (range 09:30 NY · confirm window 09:31–09:59 · 1:3 RR · 30-min order life · stop-first ·
  flat 16:00 NY), fetching live Binance **PAXG/USDT** 1-min candles, persisting
  `gt_config / gt_state / gt_events / gt_trades`, and pushing Telegram alerts.
- **Scheduler** — `pg_cron` fires `pg_net.http_get(.../gold-orb-tick?action=tick&secret=…)`
  **every 60 s**, so signals fire with the dashboard closed.
- **Dashboard** — Vercel project **`gold-orb-monitor`** → https://gold-orb-monitor.vercel.app
  (static files in `vercel-app/`; `/api/*` is a server-side rewrite to the edge function, so no
  Supabase keys are stored on Vercel). Every push to this branch auto-redeploys it.
  Note: Vercel **Deployment Protection** is on — open the site while logged in to your Vercel
  account, or turn it off in Settings → Deployment Protection for public access.

**To finish setup (owner, one-time):** set the two Telegram edge secrets
(`GOLD_TELEGRAM_TOKEN`, `GOLD_TELEGRAM_CHAT_ID`) in Supabase → Edge Functions → Secrets; the
function picks them up on the next tick with no redeploy. Config edits (spread, risk, equity)
go through `gt_config` (Supabase SQL editor) — defaults: equity 5000, risk 1%, spread 0.45,
commission 0.06/oz, leverage 15.
