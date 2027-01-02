#!/usr/bin/env python3
"""
research_engine/data_acquisition/download_manager.py

Automated acquisition of the historical XAU/USD tick dataset.

Source selection (documented in data/metadata/sources.json):
  PRIMARY  — Touhid-HZ/xauusd-tick-data-{2024,2025,2026} on GitHub (MIT licence):
             REAL spot XAU/USD tick-by-tick quotes from Dukascopy Bank SA with
             BID and ASK prices, millisecond UTC timestamps, weekly gzip CSVs
             (wNN = 7-day blocks starting Jan 1). Verified tick-for-tick against
             raw CSVs in the 2027-01-01 forensic cross-check.
  REJECTED — Dukascopy direct datafeed (Cloudflare-blocked from CI runners),
             HistData / TrueFX (manual signup + no stable programmatic access):
             documented as second-source limitation, not bypassed.

Design:
  - resumable: a week is skipped if its processed parquet already exists
  - raw gzip preserved under data/raw/<year>/ (runner-local, gitignored)
  - dedup on (timestamp, bid, ask) before aggregation; dup counts recorded
  - timestamps normalized to UTC epoch minutes; prices float64
  - aggregates BOTH bid and ask to 1-minute OHLC + tick count per minute
  - 5m/15m/30m/1h/4h candles are derived from M1 downstream (features stage)
"""
import io
import json
import os
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pandas as pd

ENGINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))       # research_engine/
RAW = os.path.join(ENGINE, "data", "raw")
PROC = os.path.join(ENGINE, "data", "processed")
META = os.path.join(ENGINE, "data", "metadata")
CACHE = "/tmp/xau_research/raw"        # runner-local bulk cache
YEARS = {2024: 53, 2025: 53, 2026: 53}  # 7-day blocks per year (w53 partial)
UA = {"User-Agent": "Mozilla/5.0 research-engine/1.0"}
T0 = time.time()


def log(m, lvl="notice"):
    print(f"::{lvl}::{m}", flush=True)


def week_urls():
    out = []
    for y, n in YEARS.items():
        for w in range(1, n + 1):
            repo = f"Touhid-HZ/xauusd-tick-data-{y}"
            out.append((y, w, f"https://raw.githubusercontent.com/{repo}/main/data/tick/XAUUSD_{y}_w{w:02d}.csv.gz"))
    return out


def fp_raw(year, week):
    return os.path.join(CACHE, f"XAUUSD_{year}_w{week:02d}.csv.gz")


def fp_m1(year, week):
    return os.path.join(PROC, f"m1-{year}-w{week:02d}.parquet")


def fp_meta(year, week):
    return os.path.join(META, f"week-{year}-w{week:02d}.json")


def download(url, dest):
    """Resumable single-file download with retries. Returns bytes or None."""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=300) as r:
                raw = r.read()
            if len(raw) > 50_000:
                with open(dest, "wb") as f:
                    f.write(raw)
                return raw
            return None
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None                     # week does not exist (partial year)
            if attempt == 3:
                log(f"{url.split('/')[-1]}: HTTP {e.code}", "warning")
            time.sleep(2 * (attempt + 1))
        except Exception as e:
            if attempt == 3:
                log(f"{url.split('/')[-1]}: {type(e).__name__} {str(e)[:90]}", "warning")
            time.sleep(2 * (attempt + 1))
    return None


def aggregate_week(gz_path):
    """Weekly tick gzip -> M1 bid+ask OHLC + tick counts (parquet) + stats."""
    bparts, apart, counts = [], [], []
    dups = 0
    for ch in pd.read_csv(gz_path, usecols=["timestamp", "bid", "ask"],
                          compression="gzip", chunksize=2_000_000,
                          dtype={"bid": "float64", "ask": "float64"}):
        n0 = len(ch)
        ch = ch.drop_duplicates(subset=["timestamp", "bid", "ask"])
        dups += n0 - len(ch)
        ts = pd.to_datetime(ch["timestamp"], format="%Y-%m-%d %H:%M:%S.%f", utc=True)
        # epoch minutes, resolution-independent (pandas 3 may parse [us]/[ms]/[ns])
        m = ((ts - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(minutes=1)).astype("int64")
        b = ch["bid"].groupby(m).agg(["first", "max", "min", "last", "count"])
        a = ch["ask"].groupby(m).agg(["first", "max", "min", "last"])
        bparts.append(b)
        apart.append(a)
    if not bparts:
        return None
    b = pd.concat(bparts).groupby(level=0).agg(
        {"first": "first", "max": "max", "min": "min", "last": "last", "count": "sum"})
    a = pd.concat(apart).groupby(level=0).agg(
        {"first": "first", "max": "max", "min": "min", "last": "last"})
    a.columns = ["ao", "ah", "al", "ac"]
    b.columns = ["bo", "bh", "bl", "bc", "n"]
    g = b.join(a, how="inner").reset_index()
    g = g[["timestamp", "bo", "bh", "bl", "bc", "ao", "ah", "al", "ac", "n"]]
    return g, int(dups)


def process_week(job):
    y, w, url = job
    if os.path.exists(fp_m1(y, w)):
        return {"week": f"{y}-w{w:02d}", "status": "cached"}
    raw = download(url, fp_raw(y, w))
    if raw is None:
        with open(fp_meta(y, w), "w") as f:
            json.dump({"week": f"{y}-w{w:02d}", "url": url, "status": "missing",
                       "fetched_at": datetime.now(timezone.utc).isoformat()}, f)
        return {"week": f"{y}-w{w:02d}", "status": "missing"}
    res = aggregate_week(fp_raw(y, w))
    if res is None:
        return {"week": f"{y}-w{w:02d}", "status": "empty"}
    g, dups = res
    os.makedirs(PROC, exist_ok=True)
    g.to_parquet(fp_m1(y, w), index=False)
    ticks = int(g["n"].sum())
    with open(fp_meta(y, w), "w") as f:
        json.dump({
            "week": f"{y}-w{w:02d}", "url": url, "status": "ok",
            "source": "Touhid-HZ/xauusd-tick-data (Dukascopy XAU/USD bid+ask ticks, MIT licence)",
            "bytes": len(raw), "ticks": ticks, "duplicates_removed": dups,
            "minutes": int(len(g)), "fetched_at": datetime.now(timezone.utc).isoformat(),
        }, f, indent=1)
    return {"week": f"{y}-w{w:02d}", "status": "ok", "ticks": ticks, "dups": dups}


def write_sources_manifest():
    os.makedirs(META, exist_ok=True)
    with open(os.path.join(META, "sources.json"), "w") as f:
        json.dump({
            "primary": {
                "name": "Touhid-HZ/xauusd-tick-data-2024 + -2025 + -2026 (GitHub)",
                "origin": "Dukascopy Bank SA spot XAU/USD tick quotes (bid & ask)",
                "licence": "MIT", "timestamps": "UTC, millisecond precision",
                "access": "raw.githubusercontent.com (public, no auth)",
                "verified": "2027-01-01 raw-tick forensic cross-check (research pipeline == raw CSV to the cent)",
            },
            "rejected": [
                {"name": "Dukascopy datafeed (datafeed.dukascopy.com)", "reason": "Cloudflare-blocked from CI runners"},
                {"name": "HistData.com", "reason": "manual signup; no stable programmatic access — documented, not bypassed"},
                {"name": "TrueFX", "reason": "monthly zip availability inconsistent for XAU/USD; signup required"},
            ],
            "second_source_verification": "NOT AVAILABLE programmatically — documented as a known limitation. "
                                          "Internal verification: raw-tick probes vs aggregates, week-boundary "
                                          "continuity, holiday separation (see data_quality_report).",
            "volume_note": "No volume/order-book/institutional-flow fields exist in tick files; "
                           "per-minute tick count is the only activity proxy. Engine must never assume volume data.",
            "written_at": datetime.now(timezone.utc).isoformat(),
        }, f, indent=1)


def run():
    os.makedirs(RAW, exist_ok=True)
    os.makedirs(PROC, exist_ok=True)
    os.makedirs(META, exist_ok=True)
    write_sources_manifest()
    jobs = week_urls()
    todo = [j for j in jobs if not os.path.exists(fp_m1(*j[:2]))]
    log(f"dataset: {len(jobs) - len(todo)}/{len(jobs)} weeks already processed · {len(todo)} to fetch")
    results = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        for i, res in enumerate(ex.map(process_week, jobs)):
            results.append(res)
            if (i + 1) % 20 == 0:
                ok = sum(1 for r in results if r.get("status") == "ok")
                ticks = sum(r.get("ticks", 0) for r in results)
                log(f"processed {i + 1}/{len(jobs)} · ok={ok} missing={sum(1 for r in results if r.get('status') == 'missing')} · {ticks:,} ticks · {time.time() - T0:.0f}s")
    ok = [r for r in results if r.get("status") == "ok"]
    missing = [r["week"] for r in results if r.get("status") == "missing"]
    ticks = sum(r.get("ticks", 0) for r in ok)
    dups = sum(r.get("dups", 0) for r in ok)
    with open(os.path.join(META, "downloads.json"), "w") as f:
        json.dump({"generated": datetime.now(timezone.utc).isoformat(),
                   "weeks_ok": len(ok), "weeks_missing": missing,
                   "total_ticks": ticks, "duplicates_removed": dups,
                   "elapsed_s": round(time.time() - T0, 1)}, f, indent=1)
    log(f"acquisition done: {len(ok)} weeks · {ticks:,} ticks · {dups:,} dups removed · missing {len(missing)}: {missing[:12]}")
    return len(ok), len(missing), ticks


if __name__ == "__main__":
    run()
