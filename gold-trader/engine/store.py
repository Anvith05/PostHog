"""SQLite persistence + Telegram notifier (auto-enabled when env tokens exist)."""
import json
import os
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
IST = ZoneInfo("Asia/Kolkata")
DB_LOCK = threading.Lock()


class Store:
    def __init__(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.path = path
        with self._conn() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS events(
                          id INTEGER PRIMARY KEY AUTOINCREMENT,
                          day TEXT, minute INTEGER, type TEXT, payload TEXT,
                          ts REAL, UNIQUE(day, minute, type))""")
            c.execute("""CREATE TABLE IF NOT EXISTS trades(
                          id INTEGER PRIMARY KEY AUTOINCREMENT,
                          day TEXT UNIQUE, side TEXT, entry REAL, stop REAL, target REAL,
                          exit_px REAL, reason TEXT, r REAL, pnl_usd REAL, oz REAL,
                          equity_after REAL)""")

    def _conn(self):
        return sqlite3.connect(self.path)

    def add_event(self, day, minute, etype, payload):
        with DB_LOCK, self._conn() as c:
            c.execute("INSERT OR IGNORE INTO events(day,minute,type,payload,ts) VALUES(?,?,?,?,?)",
                      (day, minute, etype, json.dumps(payload), time.time()))

    def day_events(self, day):
        with self._conn() as c:
            rows = c.execute("SELECT minute,type,payload FROM events WHERE day=? ORDER BY minute",
                             (day,)).fetchall()
        return [(m, t, json.loads(p)) for m, t, p in rows]

    def recent_events(self, limit=80):
        with self._conn() as c:
            rows = c.execute("SELECT day,minute,type,payload,ts FROM events ORDER BY id DESC LIMIT ?",
                             (limit,)).fetchall()
        return [dict(day=d, minute=m, type=t, payload=json.loads(p), ts=ts) for d, m, t, p, ts in rows]

    def add_trade(self, day, side, entry, stop, target, exit_px, reason, r, pnl_usd, oz, equity_after):
        with DB_LOCK, self._conn() as c:
            c.execute("""INSERT OR IGNORE INTO trades(day,side,entry,stop,target,exit_px,reason,r,pnl_usd,oz,equity_after)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                      (day, side, entry, stop, target, exit_px, reason, r, pnl_usd, oz, equity_after))

    def trades(self, limit=200):
        with self._conn() as c:
            rows = c.execute("""SELECT day,side,entry,stop,target,exit_px,reason,r,pnl_usd,oz,equity_after
                                FROM trades ORDER BY day DESC LIMIT ?""", (limit,)).fetchall()
        cols = ["day", "side", "entry", "stop", "target", "exit", "reason", "r", "pnl_usd", "oz", "equity_after"]
        return [dict(zip(cols, row)) for row in rows]

    def stats(self):
        with self._conn() as c:
            row = c.execute("SELECT COUNT(*), SUM(CASE WHEN pnl_usd>0 THEN 1 ELSE 0 END), COALESCE(SUM(pnl_usd),0) FROM trades").fetchone()
        n, wins, pnl = row
        return dict(trades=n, wins=wins or 0, pnl_usd=pnl)


class Notifier:
    """Telegram signal push. Enable by setting env:
       GOLD_TELEGRAM_TOKEN=<botfather token>  GOLD_TELEGRAM_CHAT_ID=<chat id>
    Until then every send is logged and skipped (system runs fine without it)."""

    def __init__(self):
        self.token = os.environ.get("GOLD_TELEGRAM_TOKEN", "")
        self.chat = os.environ.get("GOLD_TELEGRAM_CHAT_ID", "")
        self.enabled = bool(self.token and self.chat)
        self.log = []

    def send(self, text):
        stamp = datetime.now(IST).strftime("%d-%b %H:%M IST")
        self.log.append(f"{stamp} {text}")
        self.log = self.log[-200:]
        if not self.enabled:
            return False
        url = (f"https://api.telegram.org/bot{self.token}/sendMessage?"
               + urllib.parse.urlencode(dict(chat_id=self.chat, text=text, parse_mode="HTML")))
        try:
            urllib.request.urlopen(urllib.request.Request(url), timeout=8).read()
            return True
        except Exception as e:
            self.log.append(f"{stamp} [telegram error] {e}")
            return False


def fmt_signal(kind, side, entry, stop, target, r, oz, risk_usd, day_label=""):
    arrow = "🟢" if side == "BUY" else "🔴"
    return (f"{arrow} <b>GOLD {side} SIGNAL</b> {day_label}\n"
            f"Entry stop-order: <b>{entry:.2f}</b>\n"
            f"Stop-loss: <b>{stop:.2f}</b>  (R = {r:.2f})\n"
            f"Take-profit (1:3): <b>{target:.2f}</b>\n"
            f"Size: {oz} oz  |  Risk: ${risk_usd:.0f} (1%)\n"
            f"Cancel if opposite range side breaks or {kind}")


def fmt_exit(reason, exit_px, pnl_usd, pnl_r):
    icon = "✅" if pnl_usd > 0 else "🛑"
    return (f"{icon} <b>EXIT — {reason.upper()}</b>\n"
            f"Exit: {exit_px:.2f}\n"
            f"P/L: {pnl_usd:+.2f} USD ({pnl_r:+.2f}R)")
