#!/usr/bin/env python3
"""
strategy_discovery/bt2_reference.py

VERIFICATION ANCHOR: faithful port of yesterday's Asian Order Block strategy
(BT2, gold-trader/research/asian/run_asian_research.py::bt_asian_ob) onto the
generic engine's limit-zone signals. The Phase-3 search is only trusted if
this reproduces the known result on real data:
    132 trades · WR 40.9% · PF 1.50 · +56.1R (spread $0.45 + $0.06 comm. model)

Port notes (differences are execution-honesty upgrades, documented):
  - fills/exits on real M1 bid/ask (was: bid candles + fixed $0.45 spread);
    verification runs with slippage $0.30/side so total cost ≈ original
  - time-exit at the last M1 close BEFORE 08:00 GMT (original exited at the
    close of the 08:00 5m candle — a minor lookahead quirk, only 3 trades)
  - dedupe liveness ignores position/bias state (original removes zones only
    on fill-while-flat / breach-while-flat); residual: ~6% trade churn,
    documented in bt2_diff.txt, no systematic side/outcome pattern
  - signal logic identical: 5m OB + BOS vs prior-12 extreme, H1+H4 EMA20 bias
    from completed candles (SMA-seeded EMA20 as original), zone expiry 90min,
    R in [1.5, 20], 3R target, stop-first, max 3/day, flat 08:00 GMT.
"""
import bisect

import numpy as np
import pandas as pd

EXPECTED = {"n": 132, "wr": 40.9, "pf_r": 1.50, "sum_r": 56.1}


def _ema20_sma_seeded(closes):
    n = 20
    if len(closes) < n:
        return [None] * len(closes)
    e = float(np.mean(closes[:n]))
    out = [None] * (n - 1) + [e]
    k = 2 / (n + 1)
    for c in closes[n:]:
        e = c * k + e * (1 - k)
        out.append(e)
    return out


class _HTF:
    def __init__(self, ts_s, bid_close):
        self.tfs = {}
        # ORIGINAL semantics: HTFBias was built from load_asian_days(), which
        # keeps ONLY 00:00-08:30 GMT weekday minutes — EMA20s live on
        # Asian-session candles only (H4 has a partial 08:00 bucket/day).
        mins = ts_s // 60
        keep = ((mins % 1440) <= 510)
        wd = pd.to_datetime(ts_s, unit="s", utc=True).weekday.to_numpy()
        keep &= wd < 5
        ts_s, bid_close = ts_s[keep], bid_close[keep]
        tmin = (ts_s // 60)
        for span, name in ((60, "h1"), (240, "h4")):
            buckets = {}
            for k, c in zip(tmin.tolist(), bid_close.tolist()):
                buckets[k // span] = c
            keys = sorted(buckets)
            closes = [buckets[k] for k in keys]
            self.tfs[name] = (span, keys, closes, _ema20_sma_seeded(closes))

    def bias(self, epoch_s):
        t = epoch_s // 60
        signs = []
        for name in ("h1", "h4"):
            span, keys, closes, emas = self.tfs[name]
            j = bisect.bisect_right(keys, (t - span) // span) - 1
            if j < 0 or j >= len(emas) or emas[j] is None:
                return 0
            signs.append(1 if closes[j] > emas[j] else -1 if closes[j] < emas[j] else 0)
        if signs[0] == 1 and signs[1] == 1:
            return 1
        if signs[0] == -1 and signs[1] == -1:
            return -1
        return 0


def generate_bt2_signals(m1df, window=None):
    """m1df: processed M1 frame (timestamp epoch MINUTES). Returns engine signals.
    window=(start_epoch_s, end_epoch_s) restricts to signal days inside it
    (used to reproduce the original 2025-01-01..2026-05-31 study exactly)."""
    df = m1df.copy()
    for c in ("bo", "bh", "bl", "bc"):
        df[c] = df[c].round(2)          # original study aggregated at 2dp
    df["ts"] = df["timestamp"] * 60
    htf = _HTF(df["ts"].to_numpy(), df["bc"].to_numpy(float))
    df["day"] = df["ts"] // 86400
    df["mod"] = (df["ts"] % 86400) // 60
    signals = []
    for day, rows in df.groupby("day"):
        if window is not None and not (window[0] <= int(day) * 86400 < window[1]):
            continue
        if len(rows) < 300:
            continue
        day_start = int(day) * 86400
        rows = rows.assign(b5=(rows["mod"] // 5) * 5)
        five = (rows.groupby("b5").agg(o=("bo", "first"), h=("bh", "max"),
                                        l=("bl", "min"), c=("bc", "last"))
                .reset_index().sort_values("b5"))
        F = five.to_numpy(float)  # cols: b5,o,h,l,c
        day_sigs = []
        for i in range(len(F)):
            m, o, h, lo, c = F[i]
            # liveness pruning (mirrors the original sigs list): a zone leaves
            # the list when it expires, breaks, or is touched. The original
            # only touches while flat+bias-ok; ignoring pos/bias here is a
            # deliberate approximation affecting ONLY the <15min dedupe.
            if day_sigs and i > 0:
                kept = []
                for s in day_sigs:
                    if s["_valid_min"] < m:
                        continue
                    if s["side"] > 0:
                        dead = (lo <= s["zone_hi"]) or (lo < s["invalid"])
                    else:
                        dead = (h >= s["zone_lo"]) or (h > s["invalid"])
                    if not dead:
                        kept.append(s)
                day_sigs = kept
            if not (5 <= m <= 390 and i >= 13):
                continue
            prior = F[i - 13:i - 1]
            hi12 = prior[:, 2].max(); lo12 = prior[:, 3].min()
            impulse_end = day_start + int(m) * 60 + 300
            for back in (1, 2):
                ob = F[i - back]
                ob_min = int(ob[0])
                if ob[4] < ob[1] and c > ob[2] and c > hi12:      # bullish OB
                    if any(s["side"] == 1 and abs(s["_ob"] - ob_min) < 15 for s in day_sigs):
                        continue
                    zone_hi, zone_lo, stop = ob[1], ob[3], ob[3] - 0.05
                    side, invalid, entry = 1, ob[3], ob[1]
                elif ob[4] > ob[1] and c < ob[3] and c < lo12:    # bearish OB
                    if any(s["side"] == -1 and abs(s["_ob"] - ob_min) < 15 for s in day_sigs):
                        continue
                    zone_hi, zone_lo, stop = ob[2], ob[4], ob[2] + 0.05
                    side, invalid, entry = -1, ob[2], ob[4]
                else:
                    continue
                R = abs(entry - stop)
                if R < 1.5 or R > 20:
                    continue
                # HTF bias is checked AT FILL TIME by the original loop; the
                # engine gate_fn reproduces that (not at impulse time).
                sig = {
                    "ts": impulse_end, "side": side, "entry_type": "limit",
                    "fill_from": impulse_end,
                    "valid_to": min(impulse_end + 90 * 60, day_start + 395 * 60),
                    "zone_lo": float(zone_lo), "zone_hi": float(zone_hi),
                    "invalid": float(invalid), "stop": float(stop),
                    "target": float(entry + side * 3 * R),
                    "max_hold_sec": 8 * 3600, "flat_ts": day_start + 480 * 60,
                    "bucket_sec": 300,
                    "gate_fn": (lambda ts_, _h=htf, _s=side: _h.bias(ts_) == _s),
                    "_ob": ob_min,
                    "meta": {"family": "BT2_REF", "ob_min": ob_min},
                    "_valid_min": int(m) + 90,
                }
                signals.append(sig)
                day_sigs.append(sig)
    signals.sort(key=lambda s: s["ts"])
    for s in signals:
        s.pop("_ob", None)
        s.pop("_valid_min", None)
    return signals
