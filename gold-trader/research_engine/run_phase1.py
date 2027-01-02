#!/usr/bin/env python3
"""
research_engine/run_phase1.py — Phase 1 orchestrator: acquire + verify the dataset.

Steps: download all weekly tick files (resumable, bid+ask preserved, raw kept
runner-local) -> aggregate to M1 parquet -> run the full quality battery ->
emit acquisition + quality reports -> acceptance gate (exit 1 = REJECT).

Run: python3 gold-trader/research_engine/run_phase1.py
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = HERE
# CI runs this from the repo root; data_acquisition/ must be importable.
sys.path.insert(0, os.path.join(HERE, "data_acquisition"))


def sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True)


def main():
    import download_manager
    import data_validator

    log = print
    ok_n, miss_n, ticks = download_manager.run()
    if ok_n < 100:
        log(f"::error::only {ok_n} weeks acquired ({miss_n} missing) — dataset too small to proceed")
        return 1
    ok = data_validator.validate()
    # acquisition report (§16.I)
    import json
    meta = os.path.join(ENGINE, "data", "metadata")
    dl = json.load(open(os.path.join(meta, "downloads.json")))
    rep = ["# Dataset acquisition report", "",
           f"Generated {dl['generated']}", "",
           "| item | value |", "|---|---|",
           "| Primary source | Dukascopy XAU/USD bid+ask ticks via Touhid-HZ GitHub archives (MIT) |",
           "| Weeks acquired | " + str(ok_n) + " |",
           "| Weeks missing | " + str(miss_n) + " |",
           "| Total tick records | " + f"{ticks:,}" + " |",
           "| Duplicates removed | " + f"{dl['duplicates_removed']:,}" + " |",
           "| Bid/ask availability | both, per tick |",
           "| Spread availability | per tick (ask−bid) |",
           "| Verification | internal (raw-tick probes, continuity, holiday separation); external second source unavailable — documented |",
           "| Known limitations | no volume/order-book fields; 3 calendar years max per month analysis |"]
    out = os.path.join(ENGINE, "data", "data_quality_report", "acquisition_report.md")
    with open(out, "w") as f:
        f.write("\n".join(rep))
    log(f"acquisition report written · weeks={ok_n} ticks={ticks:,}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
