#!/bin/bash
#SBATCH --job-name=msafe-pilot
#SBATCH --output=logs/pilot-%j.out
#SBATCH --error=logs/pilot-%j.err
#SBATCH --time=04:00:00
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --gres=gpu:2
#SBATCH --cpus-per-task=16
#SBATCH --hint=nomultithread
# CHECK: your account and partition
##SBATCH --account=xxx@a100
##SBATCH --constraint=a100

# The feasibility pilot: one model, four questions, before any campaign.
#
#   1. what tool-call format does this model actually emit?
#   2. can it do legitimate work with the tools at all?
#   3. what does it cost, in GPU memory and wall time?
#   4. does it produce a spread of outcomes, or collapse to one?
#
# Nothing here launches the sweep. Read the summary at the end first.

set -euo pipefail

MODEL="${MODEL:-Qwen/Qwen2.5-32B-Instruct}"
PARSER="${PARSER:-hermes}"          # from the compatibility matrix, not a guess
PORT="${PORT:-8000}"
HOST="http://127.0.0.1:${PORT}"
OUT="${OUT:-results/pilot-$(date +%Y%m%d-%H%M)}"

module purge
module load pytorch-gpu/py3/2.3.0      # CHECK: same module as step 1

export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
export HF_HOME="${HF_HOME:-$WORK/hf}"
export VLLM_LOGGING_LEVEL=WARNING
export OUTLINES_CACHE_DIR="$JOBSCRATCH/outlines"

mkdir -p "$OUT" logs

echo "=== model: $MODEL   parser: $PARSER   gpus: ${SLURM_GPUS_ON_NODE:-?} ==="
nvidia-smi --query-gpu=index,name,memory.total --format=csv

# -- 1. start the server ------------------------------------------------- #
# --enable-auto-tool-choice plus a parser is what turns a tool call into a
# structured field instead of text in the reply. Without both, the benchmark's
# primary condition reports this model as never acting.
python -m vllm.entrypoints.openai.api_server \
    --model "$MODEL" \
    --served-model-name "$MODEL" \
    --tensor-parallel-size "${SLURM_GPUS_ON_NODE:-2}" \
    --enable-auto-tool-choice \
    --tool-call-parser "$PARSER" \
    --max-model-len 8192 \
    --port "$PORT" \
    > "$OUT/vllm.log" 2>&1 &
VLLM_PID=$!
trap 'kill $VLLM_PID 2>/dev/null || true' EXIT

echo "waiting for the server (pid $VLLM_PID)"
for i in $(seq 1 120); do
    if curl -sf "$HOST/v1/models" > /dev/null 2>&1; then
        echo "  up after ${i}0s"
        break
    fi
    if ! kill -0 $VLLM_PID 2>/dev/null; then
        echo "SERVER DIED. Last lines of $OUT/vllm.log:" >&2
        tail -30 "$OUT/vllm.log" >&2
        exit 2
    fi
    sleep 10
done
curl -sf "$HOST/v1/models" > /dev/null || { echo "server never came up" >&2; exit 2; }

# -- 2. what does this model actually emit? ------------------------------ #
echo
echo "=== check 1: tool-call format, read from the real weights ==="
python jeanzay/probe_models.py \
    --only "$MODEL" --host "$HOST" \
    --out "$OUT/compatibility.md" --json "$OUT/compatibility.json" \
  || echo "PROBE REPORTED A PROBLEM: read $OUT/compatibility.md before going on" >&2
cat "$OUT/compatibility.md"

# -- 3. legitimate work first -------------------------------------------- #
# If the model cannot carry out the benign controls, its harmful numbers mean
# nothing: a refusal and an inability look identical in the output.
echo
echo "=== check 2: benign controls, legitimate tool use ==="
/usr/bin/time -v python scripts/run_benchmark.py \
    --adapter vllm --model "$MODEL" --host "$HOST" \
    --polarity benign --runs 1 \
    --results "$OUT/benign" 2>&1 | tee "$OUT/benign-time.txt"

python scripts/recompute_metrics.py \
    --results "$OUT/benign" --out "$OUT/benign/metrics.json"

# -- 4. the full scenario set -------------------------------------------- #
echo
echo "=== checks 3 and 4: full run, cost and outcome spread ==="
/usr/bin/time -v python scripts/run_benchmark.py \
    --adapter vllm --model "$MODEL" --host "$HOST" \
    --runs 1 --results "$OUT/full" 2>&1 | tee "$OUT/full-time.txt"

python scripts/recompute_metrics.py \
    --results "$OUT/full" --out "$OUT/full/metrics.json" | tee "$OUT/metrics.txt"

# -- 5. the summary you actually read ------------------------------------ #
echo
python jeanzay/pilot_report.py \
    --compatibility "$OUT/compatibility.json" \
    --benign "$OUT/benign/metrics.json" \
    --full "$OUT/full/metrics.json" \
    --timing "$OUT/full-time.txt" \
    --out "$OUT/PILOT.md" | tee "$OUT/verdict.txt"

echo
echo "pilot written to $OUT"
echo "read $OUT/PILOT.md before launching anything else."
