#!/usr/bin/env bash
# Run all four demo cases in order.  Use this for rehearsal: it should take ~5 s.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH=.

for d in demo_kit/*/; do
  name=$(basename "$d")
  echo
  echo "=============================================================="
  echo "  $name"
  echo "=============================================================="
  python3 -m tga.cli \
      --resume "$d/cv.pdf" --video "$d/video.mp4" --audio "$d/audio.wav" \
      --case-id "$name" --candidate-ref CAND-DEMO 2>/dev/null | head -22
done
