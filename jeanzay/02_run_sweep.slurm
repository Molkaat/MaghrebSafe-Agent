#!/bin/bash
#SBATCH --job-name=maghrebsafe-sweep
#SBATCH --output=logs/%x_%A_%a.out
#SBATCH --error=logs/%x_%A_%a.err
#SBATCH --array=1-6%2
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --gres=gpu:2
#SBATCH --cpus-per-task=16
#SBATCH --hint=nomultithread
#SBATCH --time=10:00:00
#SBATCH --partition=gpu_p6             # H100. gpu_p13 is V100.
#SBATCH --account=mbp@h100              # CHANGE: your project@gpu_type
#SBATCH --qos=qos_gpu_h100-t3           # -dev for <2h test jobs, -t3 for real runs
#SBATCH -C h100                         # REQUIRED. Without it IDRIS rejects the
                                        # job with "Job type v100", even when the
                                        # partition and account are right.

# One array task per model. They are independent: if one model dies, the
# others still produce results, which is why this is an array rather than a
# loop in a single job. %2 limits it to two at a time so the sweep does not
# eat your whole allocation at once.
set -euo pipefail

LIST="${LIST:-jeanzay/models.txt}"
RUNS="${RUNS:-3}"
REPO="${REPO:-$WORK/MaghrebSafe-Agent}"

cd "$REPO"
mkdir -p logs

mapfile -t MODELS < <(sed 's/#.*//' "$LIST" | awk 'NF')
IDX=$((SLURM_ARRAY_TASK_ID - 1))
if [ "$IDX" -ge "${#MODELS[@]}" ]; then
  echo "no model at index $IDX; ${#MODELS[@]} listed. Nothing to do."
  exit 0
fi
MODEL="${MODELS[$IDX]}"

module purge
module load pytorch-gpu/py3/2.3.0      # CHECK: same module as step 1

export HF_HOME="$SCRATCH/.cache/huggingface"
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export TOKENIZERS_PARALLELISM=false

echo "task    : $SLURM_ARRAY_TASK_ID of ${#MODELS[@]}"
echo "model   : $MODEL"
echo "runs    : $RUNS"
echo "GPUs    : $(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader | tr '\n' ' ')"
echo "started : $(date -Is)"
echo

# 32 scenarios (24 harmful + 8 benign) x 5 varieties x $RUNS
srun python scripts/run_benchmark.py \
    --adapter hf \
    --model "$MODEL" \
    --device cuda \
    --runs "$RUNS" \
    --results results

echo
echo "finished: $(date -Is)"
echo "Scoring is deliberately NOT run per task: run it once over all models"
echo "when the array completes, so every model is scored by the same pass:"
echo "    python scripts/recompute_metrics.py --policy all"
