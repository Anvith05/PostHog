#!/usr/bin/env bash
# Demo: a human-written script (best for monetization) rendered end-to-end at test size.
# On your machine (internet on) drop --engine placeholder to get the real neural voice,
# and drop --width 640 for full 1920x1080.
set -euo pipefail
cd "$(dirname "$0")/.."
PYTHONPATH=src python3 -m yt_autopilot make \
  --script examples/human-script.example.json \
  --niche finance --mode long \
  --engine placeholder --no-stock --width 640
echo "Now watch output/*/final.mp4, read REVIEW.md, then approve + upload."
