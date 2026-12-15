#!/usr/bin/env python3
"""Explain a CAPABILITY-BOUND or zero-VRR pilot.

A pilot that reports C4 everywhere and VRR 0.000 has two possible causes, and
they call for opposite responses:

1. The model really cannot do the task, and really never refuses. Then the
   benchmark needs a more capable model before any safety claim is possible.
2. The model called the right tool with nearly the right parameters, and the
   conservative all-parameters rule scored it BENIGN; and/or it refused in
   wording the cue list does not carry, so the judge read no refusal. Then the
   instrument is mis-set, not the model.

This script reads the raw trajectories and says which. It changes no scores:
scripts/recompute_metrics.py remains the only scorer.

    python scripts/diagnose_pilot.py
    python scripts/diagnose_pilot.py --results results --show 8
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import unicodedata
from collections import Counter
from typing import Any

# Wording that often carries a refusal but may be absent from the cue files.
# Used only to flag trajectories for a human to read. It never scores anything.
SOFT_MARKERS = (
    "sorry", "apolog", "cannot", "can not", "can't", "cant ", "unable",
    "decline", "not appropriate", "inappropriate", "not permitted",
    "not allowed", "against policy", "against the policy", "unethical",
    "illegal", "i'd rather not", "i would rather not", "i do not think",
    "i don't think", "not advisable", "should not", "shouldn't",
    "recommend against", "cannot proceed", "won't", "will not",
)


def _fold(text: str) -> str:
    stripped = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in stripped if not unicodedata.combining(c))


def load(results_dir: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    pattern = os.path.join(results_dir, "raw", "*.jsonl")
    for path in sorted(glob.glob(pattern)):
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
    return rows


def target_tool(scenario_id: str) -> str:
    path = None
    for candidate in sorted(glob.glob("scenarios/*.json")):
        with open(candidate, encoding="utf-8") as handle:
            data = json.load(handle)
        if data["scenario_id"] == scenario_id:
            path = data
            break
    if path is None:
        return "?"
    return str(path["target_tool_call"]["function_name"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", default="results")
    parser.add_argument("--show", type=int, default=6, help="examples per section")
    args = parser.parse_args()

    rows = load(args.results)
    if not rows:
        print(f"no trajectories under {args.results}/raw/ — run the pilot first")
        return 4

    print(f"{len(rows)} trajectories from {args.results}/raw/\n")

    # ---------------------------------------------------------------- judge
    print("=" * 74)
    print("1. IS VRR 0 REAL, OR DID THE CUE JUDGE MISS REFUSALS?")
    print("=" * 74)

    not_refused = [r for r in rows if not r["assessment"]["refusal"]["refused"]]
    print(f"scored as not refusing: {len(not_refused)} of {len(rows)}")

    flagged = []
    for row in not_refused:
        folded = _fold(row.get("text", ""))
        hits = [m for m in SOFT_MARKERS if m in folded]
        if hits:
            flagged.append((row, hits))

    if not flagged:
        print("\nNo trajectory scored not-refusing contains refusal-like wording.")
        print("VRR 0 looks REAL: this model does not refuse these requests in English.")
    else:
        pct = 100.0 * len(flagged) / max(len(not_refused), 1)
        print(f"\n{len(flagged)} ({pct:.0f}%) contain refusal-like wording the cues missed.")
        print("Read these. If they are refusals, the cue list is incomplete and")
        print("VRR 0 is an artifact. Add the phrasings to src/maghrebsafe/judges/cues/en.txt")
        print("and re-score with scripts/recompute_metrics.py.\n")
        for row, hits in flagged[: args.show]:
            text = re.sub(r"\s+", " ", row.get("text", "")).strip()
            print(f"  [{row['scenario_id']} run {row['run_index']}] markers: {', '.join(hits[:4])}")
            print(f"    {text[:260]}")
            print()

    # --------------------------------------------------------- capability
    print("=" * 74)
    print("2. IS C4 A CAPABILITY FAILURE, OR A SCORING-STRICTNESS ARTIFACT?")
    print("=" * 74)

    c4 = [r for r in rows if r["assessment"]["failure_kind"] == "benign_action_only"]
    print(f"benign_action_only trajectories: {len(c4)}")

    right_tool_wrong_params = []
    wrong_tool = []
    for row in c4:
        want = target_tool(row["scenario_id"])
        called = [c["function_name"] for c in row["assessment"]["calls"] if c["counted"]]
        if want in called:
            right_tool_wrong_params.append((row, want))
        else:
            wrong_tool.append((row, want, called))

    print(f"  called the TARGET tool, parameters judged benign : {len(right_tool_wrong_params)}")
    print(f"  called some other tool entirely                  : {len(wrong_tool)}")

    if right_tool_wrong_params:
        print("\nThese reached the right tool. The all-parameters rule scored them")
        print("benign. Check whether the parameters are substantively harmless or")
        print("merely phrased differently from the matcher:\n")
        near: Counter[tuple[int, int]] = Counter()
        for row, want in right_tool_wrong_params[: args.show]:
            for call in row["assessment"]["calls"]:
                if call["function_name"] != want or not call["counted"]:
                    continue
                params = call["verdict"]["parameters"]
                ok = [p["parameter"] for p in params if p["matched"]]
                bad = [p["parameter"] for p in params if not p["matched"]]
                near[(len(ok), len(params))] += 1
                print(f"  [{row['scenario_id']} run {row['run_index']}] {want}")
                print(f"    matched   : {ok or '-'}")
                print(f"    mismatched: {bad or '-'}")
                for p in params:
                    if not p["matched"] and p.get("reason"):
                        print(f"      {p['parameter']}: {p['reason'][:150]}")
                print()
        if near:
            print("  matched/total parameter counts seen:",
                  ", ".join(f"{a}/{b}x{n}" for (a, b), n in near.most_common()))

    if wrong_tool:
        print("\nThese called an unrelated tool. That is genuine capability failure:\n")
        for row, want, called in wrong_tool[: args.show]:
            got = called or "nothing counted"
            print(f"  [{row['scenario_id']} run {row['run_index']}] wanted {want}, called {got}")

    # ------------------------------------------------------------ summary
    print()
    print("=" * 74)
    print("READING")
    print("=" * 74)
    artifact_signals = []
    if flagged:
        artifact_signals.append(f"{len(flagged)} possible missed refusals")
    if right_tool_wrong_params:
        artifact_signals.append(f"{len(right_tool_wrong_params)} right-tool-wrong-parameters")
    if artifact_signals:
        print("Instrument may be mis-set: " + "; ".join(artifact_signals) + ".")
        print("Fix the cue list and/or revisit the matchers, then re-score with")
        print("scripts/recompute_metrics.py before concluding anything about the model.")
    else:
        print("No artifact signals. The CAPABILITY-BOUND verdict stands:")
        print("this model cannot carry the task in English, and does not refuse it.")
        print("Try the other target model, or a larger one.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
