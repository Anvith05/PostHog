"""Data feeds. Every feed yields 1-minute candles: {minute (NY), open, high, low, close}.

Free sources (no API key):
  binance    Binance PAXG/USDT 1-min klines — live 24/7, tokenized spot gold, ~real-time
  dukascopy  freeserv.dukascopy.com XAU/USD 1-min candles (spot, seconds of delay)
  goldapi    api.gold-api.com spot price polled every few seconds, candles built locally
  yahoo      COMEX front-month GC=F 1-min bars (~1 min delay)
  replay     REAL FTMO MT5 minute data (2026) on an accelerated virtual clock — for
             demos/previews on weekends & holidays; same strategy pipeline.
Set with env GOLD_FEED=binance|dukascopy|goldapi|yahoo|replay.
"""
import glob
import json
import os
import time
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
UA = {"User-Agent": "gold-trader/1.0"}


def _http(url, timeout=10):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode()


def _to_ny_minute(dt_ny):
    return dt_ny.hour * 60 + dt_ny.minute


class BinanceFeed:
    """PAXG is 1:1 gold-backed (1 token = 1 troy oz); trades 24/7 with real liquidity.
    Price tracks spot XAU within ~0.05%. Best truly-free live option on weekends."""
    symbol = os.environ.get("GOLD_BINANCE_SYMBOL", "PAXGUSDT")

    def candles(self, limit=120):
        raw = _http(f"https://api.binance.com/api/v3/klines?symbol={self.symbol}&interval=1m&limit={limit}")
        ks = json.loads(raw)
        out = []
        for k in ks:
            dt = datetime.fromtimestamp(k[0] / 1000, tz=NY)
            out.append(dict(minute=_to_ny_minute(dt), open=float(k[1]), high=float(k[2]),
                            low=float(k[3]), close=float(k[4]), ts=dt))
        return out

    def spot(self):
        raw = _http(f"https://api.binance.com/api/v3/ticker/price?symbol={self.symbol}")
        return float(json.loads(raw)["price"])


class DukascopyFeed:
    """Dukascopy free chart JSON (spot XAU/USD bid, 1-min). Endpoint is used by their
    public widgets; treat as best-effort — they may change it without notice."""
    instrument = os.environ.get("GOLD_DUKAS_SYMBOL", "XAU/USD")

    def candles(self, limit=120):
        url = (f"https://freeserv.dukascopy.com/2.0/index.php?path=chart/json3&instrument="
               f"{urllib.parse.quote(self.instrument)}&offer_side=B&interval=1MIN&"
               f"splits=true&stocks=true&limit={limit}&jsonp=")
        raw = _http(url)
        data = json.loads(raw)
        rows = data.get("rows", data) if isinstance(data, dict) else data
        out = []
        for r in rows:
            ts = (r[0] if isinstance(r, list) else r["time"]) / 1000.0
            dt = datetime.fromtimestamp(ts, tz=NY)
            o, h, l, c = (r[1:5] if isinstance(r, list) else (r["open"], r["high"], r["low"], r["close"]))
            out.append(dict(minute=_to_ny_minute(dt), open=float(o), high=float(h),
                            low=float(l), close=float(c), ts=dt))
        return out

    def spot(self):
        cs = self.candles(limit=1)
        return cs[-1]["close"] if cs else None


class GoldApiFeed:
    """api.gold-api.com — free spot XAU price, no key. Candles built from polls."""
    def __init__(self):
        self._buf = {}

    def candles(self, limit=120):
        raw = _http("https://api.gold-api.com/price/XAU")
        px = float(json.loads(raw)["price"])
        now = datetime.now(NY).replace(second=0, microsecond=0)
        key = _to_ny_minute(now)
        b = self._buf.setdefault(key, dict(minute=key, open=px, high=px, low=px, close=px, ts=now))
        b["high"] = max(b["high"], px); b["low"] = min(b["low"], px); b["close"] = px
        return [self._buf[k] for k in sorted(self._buf)[-limit:]]

    def spot(self):
        return float(json.loads(_http("https://api.gold-api.com/price/XAU"))["price"])


class YahooFeed:
    """COMEX front-month gold futures GC=F, 1-min, ~1-min delay."""
    def candles(self, limit=120):
        raw = _http("https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval=1m&range=1d")
        j = json.loads(raw)
        res = j["chart"]["result"][0]
        ts = res["timestamp"]
        q = res["indicators"]["quote"][0]
        out = []
        for i, t in enumerate(ts):
            if q["open"][i] is None:
                continue
            dt = datetime.fromtimestamp(t, tz=NY)
            out.append(dict(minute=_to_ny_minute(dt), open=float(q["open"][i]),
                            high=float(q["high"][i]), low=float(q["low"][i]),
                            close=float(q["close"][i]), ts=dt))
        return out[-limit:]

    def spot(self):
        cs = self.candles(limit=1)
        return cs[-1]["close"] if cs else None


class ReplayFeed:
    """Replays REAL FTMO MT5 1-min XAU/USD data on an accelerated virtual clock.
    The strategy pipeline, state machine, sizing and logging are identical to live."""
    SPEED = float(os.environ.get("GOLD_REPLAY_SPEED", "240"))  # 240x: full day in ~2 min real
    DAYS = ["2026-02-02", "2026-02-04", "2026-03-03", "2026-04-07", "2026-05-06", "2025-10-17"]

    def __init__(self):
        import pandas as pd
        self.pd = pd
        path = "/tmp/goldbt/XAUUSD_m1_ftmo.csv"
        df = pd.read_csv(path, parse_dates=["datetime"]).sort_values("datetime")
        df["date"] = df.datetime.dt.date
        df["fmin"] = df.datetime.dt.hour * 60 + df.datetime.dt.minute
        # file clock = NY+7 -> NY minute = fmin - 420
        df["minute"] = df.fmin - 420
        self.days = {}
        for d in self.DAYS:
            want = pd.Timestamp(d).date()
            g = df[df.date == want].sort_values("fmin")
            self.days[d] = [dict(minute=int(r.minute), open=float(r.open), high=float(r.high),
                                 low=float(r.low), close=float(r.close)) for _, r in g.iterrows()]
        self.day_idx = 0
        self.t0 = time.monotonic()
        self.current_day = self.DAYS[0]
        self.virtual_now = 9 * 60  # 09:00 NY

    def _advance(self):
        elapsed = (time.monotonic() - self.t0) * self.SPEED  # virtual seconds
        # start each virtual day at 08:00 NY, roll to next day after 17:00
        vmins = elapsed / 60.0
        day_span = (17 * 60 - 8 * 60)
        day_i = int(vmins // day_span)
        if day_i != self.day_idx:
            self.day_idx = day_i
            self.current_day = self.DAYS[day_i % len(self.DAYS)]
        self.virtual_now = int(8 * 60 + vmins % day_span)

    def candles(self, limit=10000):
        self._advance()
        cs = self.days[self.current_day]
        return [c for c in cs if c["minute"] <= self.virtual_now][-limit:]

    def spot(self):
        cs = self.candles(limit=1)
        return cs[-1]["close"] if cs else None

    def virtual_day(self):
        self._advance()
        return self.current_day


def get_feed(name=None):
    name = name or os.environ.get("GOLD_FEED", "replay")
    if name == "replay":
        return ReplayFeed()
    if name == "binance":
        return BinanceFeed()
    if name == "dukascopy":
        return DukascopyFeed()
    if name == "goldapi":
        return GoldApiFeed()
    if name == "yahoo":
        return YahooFeed()
    raise ValueError(f"unknown feed {name}")
