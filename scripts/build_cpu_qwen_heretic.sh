#!/usr/bin/env bash
set -euo pipefail

HERETIC_DIR="/media/aswin/New Volume1/lmmodel/heretic"
MODELS_DIR="/media/aswin/New Volume1/lmmodel/models"
BASE_MODEL="${1:-Qwen/Qwen3-4B}"
OUT_DIR="${MODELS_DIR}/qwen3-4b-heretic-hf"

# Check available RAM before running FP16/BF16 weight alteration on a 4B model
avail_mb="$(awk '/MemAvailable/ {printf "%d", $2/1024}' /proc/meminfo)"
echo "Available RAM: ${avail_mb} MiB"
if (( avail_mb < 10000 )); then
  echo "WARNING: Weight alteration (heretic) on a 4B model in FP16/BF16 typically needs >=12 GB RAM."
  echo "Running on ${avail_mb} MiB available RAM may trigger OOM or heavy swap."
  echo "Set FORCE_HERETIC=1 to proceed anyway, or run on a >=16 GB RAM / GPU host and copy the GGUF to:"
  echo "  ${MODELS_DIR}/qwen3-4b-uncensored-q4_k_m.gguf"
  if [[ "${FORCE_HERETIC:-0}" != "1" ]]; then
    exit 1
  fi
fi

mkdir -p "$OUT_DIR"
cd "$HERETIC_DIR"
.venv/bin/python -m heretic.main --model "$BASE_MODEL" --output-dir "$OUT_DIR"
echo "Heretic weight alteration complete: $OUT_DIR"
echo "Next: quantize $OUT_DIR to Q4_K_M GGUF at ${MODELS_DIR}/qwen3-4b-uncensored-q4_k_m.gguf for CPU LocalAI."
