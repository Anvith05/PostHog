#!/usr/bin/env python3
"""Figures + yearly breakdowns for the TradeifyFX gold backtest analysis."""
import json
import math
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

RES = "/home/user/PostHog/research/results"
FIG = "/home/user/PostHog/research/figures"

# ---------- yearly ORB net R ----------
for name in ["2R_f10", "3R_f10", "2R_nofilter"]:
    t = pd.read_csv(f"{RES}/orb_trades_{name}.csv", parse_dates=["date"])
    t["year"] = t.date.dt.year
    y = t.groupby("year").agg(net_R=("net_R", "sum"), mid_R=("mid_R", "sum"), n=("net_R", "count"))
    print(name, y.round(1).to_dict("index"))

# ---------- figure 1: ORB equity curves ----------
daily = pd.read_csv(f"{RES}/ftmo_daily_closes_2025_2026.csv", parse_dates=["date"]).set_index("date")
plt.figure(figsize=(10, 5.5))
bh = 10000 * daily.close / daily.close.iloc[0]
plt.plot(bh.index, bh.values, label="Buy & hold gold", color="#888", lw=1.6)
for name, color in [("3R_f10", "#c0392b"), ("2R_f10", "#2c7fb8"), ("1R_f10", "#7fbc41"), ("2R_nofilter", "#e6a103")]:
    c = pd.read_csv(f"{RES}/orb_curve_{name}.csv", parse_dates=["date"]).set_index("date")["eq"]
    c = c.reindex(daily.index).ffill().bfill()
    plt.plot(c.index, c.values, label=name.replace("_", " "), color=color, lw=1.5)
plt.title("NY 09:30 ORB on XAU/USD with TradeifyFX costs — $10k, 0.5% risk/trade (2025-01 to 2026-05)")
plt.ylabel("Equity ($)")
plt.legend()
plt.grid(alpha=0.3)
plt.tight_layout()
plt.savefig(f"{FIG}/orb_equity.png", dpi=140)
plt.close()

# ---------- figure 2: cumulative net R ----------
plt.figure(figsize=(10, 5.5))
for name, color in [("3R_f10", "#c0392b"), ("2R_f10", "#2c7fb8"), ("2R_nofilter", "#e6a103")]:
    t = pd.read_csv(f"{RES}/orb_trades_{name}.csv", parse_dates=["date"])
    plt.plot(t.date, t.net_R.cumsum(), label=f"{name} net", color=color, lw=1.6)
    plt.plot(t.date, t.mid_R.cumsum(), label=f"{name} gross (before costs)", color=color, lw=1.0, ls="--", alpha=0.5)
plt.axhline(0, color="k", lw=0.5)
plt.title("ORB cumulative R: gross vs net of spread+commission (spread filter ≥10x where shown)")
plt.ylabel("Cumulative R")
plt.legend(fontsize=8)
plt.grid(alpha=0.3)
plt.tight_layout()
plt.savefig(f"{FIG}/orb_cumR.png", dpi=140)
plt.close()

# ---------- figure 3: swing momentum vs buy&hold ----------
df = pd.read_csv(f"{RES}/xau_daily_2004_2026.csv", parse_dates=["date"]).set_index("date")
plt.figure(figsize=(10, 5.5))
plt.plot(df.index, 10000 * df.close / df.close.iloc[0], label="Buy & hold gold", color="#888", lw=1.6)
for name, color in [("mom6m", "#2c7fb8"), ("mom12m", "#c0392b")]:
    c = pd.read_csv(f"{RES}/swing_curve_{name}.csv", parse_dates=["date"]).set_index("date")["equity"]
    plt.plot(c.index, c.values, label=f"Monthly momentum {name[3:]} (long/cash, net of swap)", color=color, lw=1.4)
plt.yscale("log")
plt.title("Gold swing: monthly momentum vs buy & hold, $10k (2004-06 to 2026-05, log scale)")
plt.ylabel("Equity ($) — log")
plt.legend()
plt.grid(alpha=0.3, which="both")
plt.tight_layout()
plt.savefig(f"{FIG}/swing_momentum.png", dpi=140)
plt.close()

# ---------- figure 4: pullback equity + cost decomposition ----------
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5))
bh = 10000 * df.close / df.close.iloc[0]
ax1.plot(df.index, bh, label="Buy & hold", color="#888", lw=1.4)
for name, color in [("pull2R", "#2c7fb8"), ("pull3R", "#c0392b"), ("pull2R_emaexit", "#7fbc41")]:
    c = pd.read_csv(f"{RES}/swing_curve_{name}.csv", parse_dates=["date"]).set_index("date")["equity"]
    ax1.plot(c.index, c.values, label=name, color=color, lw=1.3)
ax1.set_title("Pullback swing equity, $10k, 1% risk/trade")
ax1.legend(fontsize=8)
ax1.grid(alpha=0.3)

t = pd.read_csv(f"{RES}/swing_trades_pull2R.csv")
gross = t.mid_R.mean()
swap_est = t.mid_R.mean() - t.net_R.mean()
ax2.bar(["Gross\n(mid fills)", "After spread\n+ commission\n+ swap"], [gross, t.net_R.mean()],
        color=["#aaa", "#c0392b"], width=0.5)
ax2.axhline(0, color="k", lw=0.5)
ax2.set_title(f"Pullback 2R: avg R per trade ({len(t)} trades)\ncosts+swap eat {gross - t.net_R.mean():.2f}R of {gross:.2f}R")
ax2.grid(alpha=0.3, axis="y")
plt.tight_layout()
plt.savefig(f"{FIG}/swing_pullback.png", dpi=140)
plt.close()

# ---------- compact summary JSON for the writeup ----------
orb = json.load(open(f"{RES}/orb_summary.json"))
sw = json.load(open(f"{RES}/swing_summary.json"))
orb_year = {}
for name in ["3R_f10", "2R_f10"]:
    t = pd.read_csv(f"{RES}/orb_trades_{name}.csv", parse_dates=["date"])
    t["year"] = t.date.dt.year
    orb_year[name] = {int(k): [round(v.net_R.sum(), 1), int(v.net_R.count())] for k, v in t.groupby("year").__iter__()} if False else \
        {int(k): [round(g.net_R.sum(), 1), int(len(g))] for k, g in t.groupby("year")}
out = dict(orb=orb, swing=sw, orb_year=orb_year)
json.dump(out, open(f"{RES}/combined_summary.json", "w"), indent=2, default=str)
print("figures + combined summary done")
