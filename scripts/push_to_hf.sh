#!/bin/bash
# Publish the dataset to the Hugging Face Hub.
#
# On Windows, or anywhere without bash, use the portable version instead:
#   python scripts/push_to_hf.py --private
#
# Run this on your own machine. Your token stays there: log in once with
#   hf auth login
# and this script never sees or stores it.
#
#   bash scripts/push_to_hf.sh                      # uses the account you logged in as
#   bash scripts/push_to_hf.sh --private
#   bash scripts/push_to_hf.sh <other-namespace>    # e.g. an org you belong to
set -euo pipefail

VISIBILITY=""
NAMESPACE=""
for arg in "$@"; do
  case "$arg" in
    --private) VISIBILITY="--private" ;;
    --*) echo "unknown option: $arg" >&2; exit 2 ;;
    *) NAMESPACE="$arg" ;;
  esac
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

# Default to whoever is logged in, rather than asking for a username that is
# easy to get subtly wrong.
if [ -z "$NAMESPACE" ]; then
  NAMESPACE="$(hf auth whoami | head -1 | tr -d '[:space:]')"
  if [ -z "$NAMESPACE" ]; then
    echo "could not read your username from 'hf auth whoami'" >&2
    echo "pass it explicitly: bash scripts/push_to_hf.sh <your-hf-username>" >&2
    exit 3
  fi
fi

REPO="$NAMESPACE/MaghrebSafe-Agent"
echo "publishing to $REPO"
echo "press Ctrl-C now if that namespace is wrong"
sleep 3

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
echo "If the namespace was wrong, delete it on the Hub and re-run with the right one."
