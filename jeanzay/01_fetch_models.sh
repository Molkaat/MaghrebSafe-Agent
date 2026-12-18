#!/bin/bash
# Run this ON A LOGIN NODE. It is the only step with network access.
# Compute nodes cannot download anything, so every model must be cached first.
set -euo pipefail

LIST="${1:-jeanzay/models.txt}"
export HF_HOME="$SCRATCH/.cache/huggingface"
mkdir -p "$HF_HOME"

module purge
module load pytorch-gpu/py3/2.3.0      # CHECK: `module avail pytorch-gpu`

mapfile -t MODELS < <(sed 's/#.*//' "$LIST" | awk 'NF')
echo "${#MODELS[@]} model(s) to cache into $HF_HOME"
echo

FAILED=()
for m in "${MODELS[@]}"; do
  echo "--- $m"
  if python -c "
from huggingface_hub import snapshot_download
snapshot_download('$m', allow_patterns=['*.json','*.safetensors','*.model','*.txt'])
print('  cached')
"; then :; else
    echo "  FAILED. If it is gated, accept the licence on huggingface.co and run 'hf auth login'."
    FAILED+=("$m")
  fi
done

echo
if [ ${#FAILED[@]} -gt 0 ]; then
  echo "could not cache: ${FAILED[*]}"
  echo "comment those out of $LIST before submitting the sweep."
  exit 1
fi
echo "all cached. Now: sbatch jeanzay/02_run_sweep.slurm"
