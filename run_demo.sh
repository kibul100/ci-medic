#!/bin/sh
# One-command demo: copies the seeded broken project, runs CI Medic on it
# unattended, and prints the replay of the run.
set -e
cd "$(dirname "$0")"
PYTHONPATH=src python3 -m medic demo
LATEST=$(ls -t traces/*.jsonl | head -1)
echo
echo "=== replay of the run ==="
PYTHONPATH=src python3 -m medic replay --trace "$LATEST"
