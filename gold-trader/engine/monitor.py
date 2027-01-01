"""Background monitor: runs the strategy continuously, website open or not.

- live mode: polls the chosen feed every POLL_SECONDS, evaluates the current NY day.
- replay mode (default in sandbox): accelerated virtual clock over REAL 2026 FTMO data.
Every new strategy event is persisted and pushed to Telegram (if configured).
"""
import os
import threading
import time
import traceback
from datetime import datetime
from zoneinfo import ZoneInfo

from .strategy import StrategyConfig, evaluate
from .feeds import get_feed, ReplayFeed
from .store import Store, Notifier, fmt_signal, fmt_exit
from . import strategy as strat

NY = ZoneInfo("America/New_York")
IST = ZoneInfo("Asia/Kolkata")
DB_PATH = os.environ.get("GOLD_DB", os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "trader.db"))
POLL_SECONDS = float(os.environ.get("GOLD_POLL_SECONDS", "4"))


def ist_str(dt_ny):
    return dt_ny.astimezone(IST).strftime("%H:%M")


class Monitor(threading.Thread):
    def __init__(self, feed_name=None):
        super().__init__(daemon=True, name="gold-monitor")
        self.feed_name = feed_name or os.environ.get("GOLD_FEED", "replay")
        self.cfg = StrategyConfig()
        self.store = Store(DB_PATH)
        self.notifier = Notifier()
        self.feed = get_feed(self.feed_name)
        self.is_replay = isinstance(self.feed, ReplayFeed)
        self.candles = []
        self.last_state = None
        self.seen_events = set()
        self.last_spot = None
        self.feed_ok = True
        self.started_at = time.time()
        self.equity = self.cfg.equity

    # ------------- main loop -------------
    def run(self):
        while True:
            try:
                self.tick()
            except Exception:
                traceback.print_exc()
                self.feed_ok = False
            time.sleep(0.5 if self.is_replay else POLL_SECONDS)

    def now_ny_minute(self):
        if self.is_replay:
            return self.feed.virtual_now
        n = datetime.now(NY)
        return n.hour * 60 + n.minute

    def now_ny(self):
        if self.is_replay:
            d = self.feed.current_day
            h, m = divmod(self.feed.virtual_now, 60)
            return datetime.strptime(d, "%Y-%m-%d").replace(hour=h, minute=m, tzinfo=NY)
        return datetime.now(NY)

    def day_label(self):
        return self.feed.current_day if self.is_replay else datetime.now(NY).strftime("%Y-%m-%d")

    def tick(self):
        try:
            cs = self.feed.candles()
            self.feed_ok = True
        except Exception:
            self.feed_ok = False
            return
        if not cs:
            return
        self.candles = cs
        self.last_spot = cs[-1]["close"]
        day = self.day_label()
        now_min = self.now_ny_minute()
        # evaluate only with candles of the current (virtual) day
        res = evaluate(self.candles, self.cfg)
        state = res["state"]
        # emit events that have 'happened' (minute <= now) and are new
        for minute, etype, payload in res["events"]:
            if minute > now_min:
                continue
            key = (day, minute, etype)
            if key in self.seen_events:
                continue
            self.seen_events.add(key)
            self.store.add_event(day, minute, etype, payload)
            self._notify_event(etype, payload, day, minute)
            if etype == "EXIT":
                self._record_trade(day, res, payload)
        self.last_state = res

    def _notify_event(self, etype, payload, day, minute):
        t = self.notifier
        if etype == "SIGNAL_ORDER_PLACED":
            t.send(fmt_signal("order expiry", payload["side"], payload["order"], payload["stop"],
                              payload["target"], payload["R"], payload["oz"], payload["risk_usd"],
                              day_label=f"({day} {ist_str(self.now_ny())})"))
        elif etype == "ENTRY_FILLED":
            t.send(f"⚡ <b>FILLED</b> {payload['side']} @ {payload['entry']:.2f} — SL {payload['stop']:.2f} / TP {payload['target']:.2f}")
        elif etype == "EXIT":
            t.send(fmt_exit(payload["reason"], payload["exit"], payload["pnl_usd"], payload["pnl_R"]))
        elif etype == "RANGE_SET":
            t.send(f"📏 09:30 range set {payload['range_low']:.2f}–{payload['range_high']:.2f} "
                   f"(height ${payload['height']:.2f}) — watching 09:31–09:59 NY ({ist_str(self.now_ny())} IST)")

    def _record_trade(self, day, res, exit_payload):
        pos = res.get("position")
        if not pos:
            return
        self.equity += pos["net_usd"]
        self.cfg.equity = self.equity
        self.store.add_trade(day, "BUY" if pos["direction"] == 1 else "SELL",
                             round(pos["entry"], 2), round(pos["stop"], 2), round(pos["target"], 2),
                             round(pos["exit_px"], 2), pos["reason"], round(pos["R"], 2),
                             round(pos["net_usd"], 2), pos["oz"], round(self.equity, 2))

    # ------------- snapshots for the API -------------
    def snapshot(self):
        ny = self.now_ny()
        res = self.last_state or {}
        pos = res.get("position")
        # build display state from EMITTED events only (never leak the rest of the day)
        events = self.store.day_events(self.day_label())
        sig = next((p for m, t, p in reversed(events) if t == "SIGNAL_ORDER_PLACED"), None)
        filled = any(t == "ENTRY_FILLED" for m, t, p in events)
        exitd = next((p for m, t, p in reversed(events) if t == "EXIT"), None)
        if exitd:
            state = "TRADED"
        elif filled:
            state = "IN_POSITION"
        elif sig:
            state = "ORDER_PENDING"
        elif any(t == "FILTER_FAIL" for m, t, p in events):
            state = "SKIPPED_FILTER"
        elif any(t == "DAY_SKIPPED_BOTH_BREAK" for m, t, p in events):
            state = "SKIPPED_BOTH_BREAK"
        elif any(t == "RANGE_SET" for m, t, p in events):
            state = "RANGE_SET"
        else:
            state = res.get("state", "BOOTING")
        if self.now_ny_minute() < 570:
            state = "PRE_OPEN"
        if not exitd:
            pos = None   # position data is end-of-day until the exit actually fires
        order = sig if (sig and not filled and not exitd) else None
        stats = self.store.stats()
        return dict(
            mode="replay (REAL 2026 data, accelerated clock)" if self.is_replay else f"live feed: {self.feed_name}",
            feed_ok=self.feed_ok,
            feed_name=self.feed_name,
            telegram=self.notifier.enabled,
            virtual_day=self.day_label(),
            ny_time=ny.strftime("%H:%M:%S"),
            ist_time=datetime.now(IST).strftime("%H:%M:%S"),
            ny_minute=self.now_ny_minute(),
            spot=self.last_spot,
            state=state,
            range_high=res.get("range_high"),
            range_low=res.get("range_low"),
            order=order,
            position=pos,
            equity=round(self.equity, 2),
            stats=stats,
            events=[dict(minute=m, type=t, payload=p, ist=ist_str(self.now_ny())) for m, t, p in events],
            config=self.cfg.as_dict(),
            notifier_log=self.notifier.log[-12:],
        )
