#!/usr/bin/env bash
set -euo pipefail

cd /AIRvePFS/dair/ygb-data/workspace/aidd

if [ -f ".env" ]; then
  set -a
  # shellcheck disable=SC1091
  . ".env"
  set +a
fi

DATA_ROOT="data/test_set"
INPUT_FILE="data/sample-20260507T084140Z-3-001/sample/decompdiff_vina_docked_pose_checked.pt"
OUTPUT_DIR="results"

LLM="${LLM:-${AIDD_LLM:-deepseek-v4-flash}}"
MAX_POCKETS=2
SAMPLES_PER_POCKET=5
NUM_WORKERS=10
NUM_ROUNDS=5
SEED=2025
TRACE_LLM=1

PYTHONPATH="src:${PYTHONPATH:-}" python scripts/reproduce_cidd.py \
  --real \
  --data-root "$DATA_ROOT" \
  --input "$INPUT_FILE" \
  --output-dir "$OUTPUT_DIR" \
  --llm "$LLM" \
  --max-pockets "$MAX_POCKETS" \
  --samples-per-pocket "$SAMPLES_PER_POCKET" \
  --num-workers "$NUM_WORKERS" \
  --num-rounds "$NUM_ROUNDS" \
  --seed "$SEED"
