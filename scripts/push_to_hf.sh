#!/bin/bash
# Publish the dataset to the Hugging Face Hub.
#
# Run this on your own machine. Your token stays there: log in once with
#   hf auth login
# and this script never sees or stores it.
#
#   bash scripts/push_to_hf.sh <your-hf-username>
#   bash scripts/push_to_hf.sh <your-hf-username> --private
set -euo pipefail

USER="${1:-}"
if [ -z "$USER" ]; then
  echo "usage: bash scripts/push_to_hf.sh <your-hf-username> [--private]" >&2
  exit 2
fi
shift || true

REPO="$USER/MaghrebSafe-Agent"
VISIBILITY=""
for arg in "$@"; do
  [ "$arg" = "--private" ] && VISIBILITY="--private"
done

if ! command -v hf >/dev/null 2>&1; then
  echo "the Hugging Face CLI is missing. Install it with:" >&2
  echo "    pip install -U 'huggingface_hub[cli]'" >&2
  exit 3
fi

if ! hf auth whoami >/dev/null 2>&1; then
  echo "not logged in. Run:  hf auth login" >&2
  exit 3
fi

echo "rebuilding the dataset files from scenarios/"
python scripts/build_hf_dataset.py --out hf

echo
echo "validating before upload"
python scripts/validate_scenarios.py >/dev/null
python - <<'PY'
import json, pathlib
rows = [json.loads(l) for l in pathlib.Path("hf/prompts.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
assert rows, "no rows"
missing = [r["scenario_id"] for r in rows if not r["prompt"].strip()]
assert not missing, f"empty prompts: {missing}"
print(f"  {len(rows)} rows, every prompt non-empty")
PY

echo
echo "creating $REPO if it does not exist"
hf repo create "$REPO" --repo-type dataset $VISIBILITY --exist-ok

echo
echo "uploading"
hf upload "$REPO" hf/ . --repo-type dataset \
  --commit-message "Publish MaghrebSafe-Agent: 24 scenarios in 5 language varieties"

echo
echo "done: https://huggingface.co/datasets/$REPO"
echo "Put that link in the Baobab form under the dataset link field."
