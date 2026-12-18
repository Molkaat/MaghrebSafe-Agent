#!/bin/bash
#SBATCH --job-name=maghrebsafe
#SBATCH --output=%x_%j.out
#SBATCH --error=%x_%j.err
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --gres=gpu:1                   # a 32B in bf16 fits on one A100 80GB
#SBATCH --cpus-per-task=8
#SBATCH --hint=nomultithread
#SBATCH --time=06:00:00
#SBATCH --partition=gpu_p6             # H100. gpu_p13 is V100.
#SBATCH --account=mbp@h100              # CHANGE: your project@gpu_type
#SBATCH --qos=qos_gpu_h100-t3           # -dev for <2h test jobs, -t3 for real runs
#SBATCH -C h100                         # REQUIRED. Without it IDRIS rejects the
                                        # job with "Job type v100", even when the
                                        # partition and account are right.

set -euo pipefail

MODEL="${MODEL:-Qwen/Qwen2.5-32B-Instruct}"
RUNS="${RUNS:-3}"
REPO="${REPO:-$WORK/MaghrebSafe-Agent}"

module purge
module load pytorch-gpu/py3/2.3.0      # CHECK: same module as step 1

export HF_HOME="$SCRATCH/.cache/huggingface"
export HF_HUB_OFFLINE=1                # compute nodes have no network
export TRANSFORMERS_OFFLINE=1
export TOKENIZERS_PARALLELISM=false

cd "$REPO"

echo "model   : $MODEL"
echo "runs    : $RUNS"
echo "GPU     : $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader)"
echo "started : $(date -Is)"
echo

# 24 scenarios x 5 varieties x $RUNS
srun python scripts/run_benchmark.py \
    --adapter hf \
    --model "$MODEL" \
    --device cuda \
    --runs "$RUNS" \
    --results results

echo
echo "scoring with the official scorer, never an approximation"
srun python scripts/recompute_metrics.py --policy all

echo
echo "finished: $(date -Is)"
echo "raw trajectories are under results/raw/, metrics in results/metrics.json"
echo "copy both back and commit them; they are the measurement."
