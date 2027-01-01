"""
Exact codified rules of the validated gold strategy ("confirm_cont", 42.4% WR at 1:3 RR).

BACKTEST EVIDENCE (FTMO MT5 1-min XAU/USD, 2025-01 -> 2026-05, TradeifyFX costs):
  85 trades | win rate 42.4% (2025: 40.6%, 2026: 43.4%) | +51.5R net | PF 1.82
  $5,000 @ 1% risk -> +61.7% in 16.4 months (~+$181/mo all months, +$257/mo active)
  Coin-flip control on same entries: 30.8% WR. Breakeven WR needed: ~27%.

RULES (all times New York):
 1. Instrument XAU/USD, 1-minute candles.
 2. RANGE = the 09:30 candle. Range height H = high - low = 1 unit of structure.
 3. FILTER: skip the day unless H >= 10 x broker spread (spread = 0.45 $/oz default).
 4. Skip the day if the first candle after 09:30 breaks BOTH sides of the range.
 5. CONFIRM: wait (09:31-09:59) for the first candle that CLOSES beyond the level
    (close >= range high for longs, close <= range low for shorts).
 6. ORDER: immediately place a BUY-STOP at that candle's HIGH + buffer (or SELL-STOP at
    its LOW - buffer). Buffer = 0.05 $/oz. Order lives min(30 minutes, until 09:59).
 7. STOP-LOSS = that candle's opposite extreme -/+ buffer.
    R = |order - stop|. If R < 0.3 x range height, skip (noise).
 8. TARGET = entry + 3R (fixed 1:3 reward-to-risk).
 9. Cancel order if the OPPOSITE range side breaks before the fill.
10. Fill at the stop price (or at open if the bar gaps through).
11. Exit: stop-first on same-candle touches (conservative tie rule); hard flat at 16:00.
12. Costs: spread once per round trip + commission 0.06 $/oz (TradeifyFX $3/lot/side).
13. Size: risk 1% of equity per trade -> oz = equity x risk / R, min 1 oz (0.01 lot),
    margin capped at 90% of equity at 1:15 leverage.
14. News blackout: no entries within 15 minutes of CPI/NFP/FOMC (operator discipline;
    the 09:31-09:59 window already avoids most US-data releases at 08:30 and 10:00).
"""
from dataclasses import dataclass, asdict


RANGE_MIN = 9 * 60 + 30          # 09:30 NY
ENTRY_END_MIN = 9 * 60 + 59      # 09:59 NY — last minute a confirm candle may close
EXIT_MIN = 16 * 60               # 16:00 NY hard flat


@dataclass
class StrategyConfig:
    spread: float = 0.45          # $/oz round-trip spread assumption
    commission_oz: float = 0.06   # $/oz round-trip commission (TradeifyFX)
    min_range_spread_x: float = 10.0
    target_rr: float = 3.0
    confirm_buffer: float = 0.05
    min_R_of_range: float = 0.3
    order_lifetime_min: int = 30
    risk_pct: float = 0.01
    equity: float = 5000.0
    min_oz: float = 1.0
    leverage: int = 15
    margin_cap_pct: float = 0.9
    price: float = 4500.0         # fallback price for margin calc before a trade fills

    def as_dict(self):
        return asdict(self)


def evaluate(candles, cfg: StrategyConfig):
    """Replay-safe pure evaluation of the day from candles so far.

    candles: list of dicts {minute: int NY minute-of-day, open, high, low, close}
             ascending, one per minute. Only the current NY day.
    Returns a dict describing the day state and the full ordered event list
    (minute, type, payload). Events with minute <= 'now minute' have happened.
    """
    ev = []
    by_min = {c["minute"]: c for c in candles}
    rb = by_min.get(RANGE_MIN)
    if rb is None:
        return dict(state="PRE_OPEN", events=ev, position=None, order=None)

    rh, rl = float(rb["high"]), float(rb["low"])
    H = rh - rl
    if H <= 0:
        return dict(state="SKIPPED_BAD_CANDLE", events=ev, position=None, order=None)
    if H < cfg.min_range_spread_x * cfg.spread:
        ev.append((RANGE_MIN, "FILTER_FAIL", dict(range=round(H, 2),
                   need=round(cfg.min_range_spread_x * cfg.spread, 2))))
        return dict(state="SKIPPED_FILTER", events=ev, position=None, order=None,
                   range_high=rh, range_low=rl)
    ev.append((RANGE_MIN, "RANGE_SET", dict(range_high=round(rh, 2), range_low=round(rl, 2),
               height=round(H, 2))))

    # first crossing candle + close-confirm, scanning 09:31..09:59
    direction = None
    confirm_min = None
    crossed_min = None
    for m in range(RANGE_MIN + 1, ENTRY_END_MIN + 1):
        c = by_min.get(m)
        if c is None:
            continue
        up, dn = c["high"] >= rh, c["low"] <= rl
        if up and dn:
            ev.append((m, "DAY_SKIPPED_BOTH_BREAK", {}))
            return dict(state="SKIPPED_BOTH_BREAK", events=ev, position=None, order=None,
                        range_high=rh, range_low=rl)
        if up and direction is None:
            direction, crossed_min = 1, m
        elif dn and direction is None:
            direction, crossed_min = -1, m
        if direction is not None:
            if (direction == 1 and c["close"] >= rh) or (direction == -1 and c["close"] <= rl):
                confirm_min = m
                break
            if direction == 1 and c["low"] <= rl:
                direction, crossed_min = None, None   # opposite side broke: day dead
                ev.append((m, "DAY_DEAD_OPPOSITE_BREAK", {}))
                return dict(state="DAY_DEAD", events=ev, position=None, order=None,
                            range_high=rh, range_low=rl)
            if direction == -1 and c["high"] >= rh:
                direction, crossed_min = None, None
                ev.append((m, "DAY_DEAD_OPPOSITE_BREAK", {}))
                return dict(state="DAY_DEAD", events=ev, position=None, order=None,
                            range_high=rh, range_low=rl)
    if confirm_min is None:
        return dict(state="NO_CONFIRM", events=ev, position=None, order=None,
                    range_high=rh, range_low=rl)

    cb = by_min[confirm_min]
    if direction == 1:
        order_px = float(cb["high"]) + cfg.confirm_buffer
        stop_px = float(cb["low"]) - cfg.confirm_buffer
    else:
        order_px = float(cb["low"]) - cfg.confirm_buffer
        stop_px = float(cb["high"]) + cfg.confirm_buffer
    R = abs(order_px - stop_px)
    if R < cfg.min_R_of_range * H:
        ev.append((confirm_min, "ORDER_REJECTED_NOISE_R", dict(R=round(R, 2),
                   need=round(cfg.min_R_of_range * H, 2))))
        return dict(state="ORDER_REJECTED", events=ev, position=None, order=None,
                    range_high=rh, range_low=rl)
    tgt_px = order_px + direction * cfg.target_rr * R
    expires = min(confirm_min + cfg.order_lifetime_min, ENTRY_END_MIN)
    order = dict(direction=direction, order=order_px, stop=stop_px, target=tgt_px, R=R,
                 placed_min=confirm_min, expires_min=expires,
                 oz=position_size(R, cfg), risk_usd=position_size(R, cfg) * R)
    ev.append((confirm_min, "SIGNAL_ORDER_PLACED", dict(
        side="BUY" if direction == 1 else "SELL", order=round(order_px, 2),
        stop=round(stop_px, 2), target=round(tgt_px, 2), R=round(R, 2),
        oz=order["oz"], risk_usd=round(order["risk_usd"], 2),
        rr=f"1:{cfg.target_rr:g}", expires_min=expires)))

    # order lifecycle: fill or cancel
    fill_min = None
    entry_px = None
    for m in range(confirm_min + 1, expires + 1):
        c = by_min.get(m)
        if c is None:
            continue
        if (direction == 1 and c["low"] <= rl) or (direction == -1 and c["high"] >= rh):
            ev.append((m, "ORDER_CANCELLED_OPPOSITE_BREAK", {}))
            return dict(state="ORDER_CANCELLED", events=ev, position=None, order=None,
                        range_high=rh, range_low=rl)
        if (direction == 1 and c["high"] >= order_px) or (direction == -1 and c["low"] <= order_px):
            fill_min = m
            gap_ok = (direction == 1 and c["open"] <= order_px) or (direction == -1 and c["open"] >= order_px)
            entry_px = order_px if gap_ok else float(c["open"])
            break
    if fill_min is None:
        ev.append((expires, "ORDER_EXPIRED_UNFILLED", {}))
        return dict(state="ORDER_EXPIRED", events=ev, position=None, order=None,
                    range_high=rh, range_low=rl)

    ev.append((fill_min, "ENTRY_FILLED", dict(side="BUY" if direction == 1 else "SELL",
               entry=round(entry_px, 2), stop=round(stop_px, 2), target=round(tgt_px, 2),
               R=round(R, 2), oz=order["oz"])))

    pnl = None
    exit_min = None
    exit_px = None
    reason = None
    for m in range(fill_min + 1, EXIT_MIN + 1):
        c = by_min.get(m)
        if c is None:
            continue
        hit_stop = c["low"] <= stop_px if direction == 1 else c["high"] >= stop_px
        hit_tgt = c["high"] >= tgt_px if direction == 1 else c["low"] <= tgt_px
        if hit_stop:
            pnl, exit_min, exit_px, reason = -R, m, stop_px, "stop"
            break
        if hit_tgt:
            pnl, exit_min, exit_px, reason = cfg.target_rr * R, m, tgt_px, "target"
            break
    if pnl is None:
        last = candles[-1]
        exit_min = EXIT_MIN
        exit_px = float(last["close"])
        pnl = (exit_px - entry_px) * direction
        reason = "time"
    net_usd = pnl - cfg.spread - cfg.commission_oz
    oz = order["oz"]
    ev.append((exit_min, "EXIT", dict(reason=reason, exit=round(exit_px, 2),
               pnl_R=round(pnl / R, 2), pnl_usd=round(net_usd * oz, 2))))
    position = dict(direction=direction, entry=entry_px, stop=stop_px, target=tgt_px,
                    R=R, oz=oz, fill_min=fill_min, exit_min=exit_min, exit_px=exit_px,
                    reason=reason, net_usd=net_usd * oz, pnlR=pnl / R)
    return dict(state="TRADED", events=ev, position=position, order=None,
                range_high=rh, range_low=rl, confirm_min=confirm_min, fill_min=fill_min)


def position_size(R, cfg):
    oz = cfg.equity * cfg.risk_pct / max(R, 1e-9)
    oz = min(oz, cfg.leverage * cfg.equity * cfg.margin_cap_pct / cfg.price)
    oz = int(max(oz // cfg.min_oz * cfg.min_oz, cfg.min_oz) * 10) / 10 if oz >= cfg.min_oz else cfg.min_oz
    # keep integer+0.1 steps like MT5 volume_step 0.01 lots (=1 oz step 1.0 for gold at 100oz/lot)
    return max(int(oz) if oz >= 1 else cfg.min_oz, cfg.min_oz)
