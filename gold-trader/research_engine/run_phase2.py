#!/usr/bin/env python3
"""
research_engine/run_phase2.py — Phase 2 orchestrator: features + regime detection.

Reuses the Phase-1 processed M1 parquets when present; otherwise runs the
Phase-1 downloader first (runner-local cache). Env overrides for local tests:
  PHASE2_PROC=<dir>           use M1 parquets from <dir> instead of data/processed
  PHASE2_SKIP_DOWNLOAD=1      never download (fail if no parquets found)

Run: python3 gold-trader/research_engine/run_phase2.py
"""
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "data_acquisition"))
sys.path.insert(0, os.path.join(HERE, "features"))
sys.path.insert(0, os.path.join(HERE, "regime_detection"))
T0 = time.time()


def main():
    proc = os.environ.get("PHASE2_PROC", os.path.join(HERE, "data", "processed"))
    have = os.path.isdir(proc) and len([f for f in os.listdir(proc) if f.endswith(".parquet")]) >= 100
    if not have and os.environ.get("PHASE2_SKIP_DOWNLOAD") != "1":
        import download_manager
        download_manager.run()
    import features as F
    import train_regime
    print("::notice::loading M1 parquets", flush=True)
    try:
        m1 = F.load_all_m1(proc)
    except Exception:
        for line in traceback.format_exc().splitlines()[-18:]:
            print(f"::error::{line}", flush=True)
        raise
    print(f"::notice::M1 rows {len(m1):,} ({time.time() - T0:.0f}s)", flush=True)
    feats = F.build_features(m1)
    feats.to_parquet(os.path.join(HERE, "data", "processed", "features15m.parquet"), index=False) \
        if os.path.isdir(os.path.join(HERE, "data", "processed")) else None
    print(f"::notice::15m bars {len(feats):,} · cols {len(feats.columns)} ({time.time() - T0:.0f}s)", flush=True)
    F.write_feature_list()
    metrics = train_regime.run(feats)
    print(f"::notice::phase2 done in {time.time() - T0:.0f}s · "
          f"HGB {metrics['hgb_test_accuracy']} vs rule {metrics['rule_test_accuracy']}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
