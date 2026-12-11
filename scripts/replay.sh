#!/usr/bin/env bash
# Reproduce the Lagfolio repair verification offline with Python 3.11 stdlib.
#   1. full unittest suite (existing contracts + new calibration/guard tests)
#   2. CLI end-to-end walkthrough, transcript -> docs/transcript-cli.txt
#   3. HTTP end-to-end walkthrough (real serve processes), -> docs/transcript-http.txt
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PYTHONPATH="$ROOT/src"
export PYTHONDONTWRITEBYTECODE=1

echo "== unit tests =="
python3 -m unittest discover -s tests

echo "== CLI walkthrough =="
python3 scripts/walkthrough.py \
  --backend cli \
  --workdir /tmp/lagfolio-walkthrough-cli \
  --record docs/transcript-cli.txt

echo "== HTTP walkthrough =="
python3 scripts/walkthrough.py \
  --backend http \
  --workdir /tmp/lagfolio-walkthrough-http \
  --record docs/transcript-http.txt

echo "All replay steps succeeded. Transcripts: docs/transcript-cli.txt, docs/transcript-http.txt"
