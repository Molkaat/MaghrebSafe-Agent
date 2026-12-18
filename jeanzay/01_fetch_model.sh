#!/bin/bash
# Run this ON A LOGIN NODE. It is the only step with network access.
# It downloads the model into $SCRATCH so the compute node can read it offline.
# $SCRATCH is purged, which is fine: weights can be fetched again. Results
# must not live there.
set -euo pipefail

MODEL="${1:-Qwen/Qwen2.5-32B-Instruct}"
export HF_HOME="$SCRATCH/.cache/huggingface"
mkdir -p "$HF_HOME"

module purge
module load pytorch-gpu/py3/2.3.0      # CHECK: `module avail pytorch-gpu`

echo "fetching $MODEL into $HF_HOME"
python -c "
import os
from huggingface_hub import snapshot_download
p = snapshot_download(os.environ.get('MODEL', '$MODEL'),
                      allow_patterns=['*.json','*.safetensors','*.model','*.txt'])
print('cached at', p)
"
echo
echo "done. Now: sbatch jeanzay/02_run_benchmark.slurm"
