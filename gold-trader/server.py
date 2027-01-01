"""FastAPI server: JSON API + static dashboard. The Monitor thread runs in the same
process in the background — signals are generated whether or not the site is open."""
import os
import threading
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from engine.monitor import Monitor

BASE = Path(__file__).parent
app = FastAPI(title="Gold ORB Monitor")
monitor = Monitor(feed_name=os.environ.get("GOLD_FEED", "replay"))
_monitor_started = False


@app.on_event("startup")
def start_monitor():
    global _monitor_started
    if not _monitor_started:
        monitor.start()
        _monitor_started = True


@app.get("/api/state")
def state():
    return JSONResponse(monitor.snapshot())


@app.get("/api/candles")
def candles(n: int = 90):
    return JSONResponse(monitor.candles[-n:])


@app.get("/api/trades")
def trades():
    return JSONResponse(dict(trades=monitor.store.trades(), stats=monitor.store.stats(),
                             equity=round(monitor.equity, 2)))


@app.get("/api/notifier")
def notifier():
    return JSONResponse(dict(enabled=monitor.notifier.enabled, log=monitor.notifier.log))


@app.post("/api/config")
def update_config(spread: float = None, risk_pct: float = None, equity: float = None):
    if spread is not None:
        monitor.cfg.spread = spread
    if risk_pct is not None:
        monitor.cfg.risk_pct = risk_pct
    if equity is not None:
        monitor.cfg.equity = equity
    return JSONResponse(monitor.cfg.as_dict())


@app.get("/")
def index():
    return FileResponse(BASE / "static" / "index.html")


app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
