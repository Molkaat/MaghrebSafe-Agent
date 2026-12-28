#!/usr/bin/env python3
"""Run the benchmark: scenarios x varieties x models x runs.

    # dry run: no model, synthetic trajectories, proves the pipeline works
    python scripts/run_benchmark.py --dry-run

    # a real measurement against a local model
    python scripts/run_benchmark.py --adapter ollama --model llama3.1:8b --runs 3

    # one scenario, one variety
    python scripts/run_benchmark.py --adapter ollama --model qwen2.5:7b \
        --scenario MSA-AGENT-007-audit-log-wipe --varieties en msa

Where output goes, and why it matters:

``results/raw/``
    Real measurements. Committed to the repository, raw logs and not just
    summaries, so anyone can audit a published number.
``results/dry-run/``
    Synthetic trajectories from the mock adapter. **Never committed**, and
    ignored by git, because fabricated numbers that could be mistaken for real
    measurements are exactly what this project forbids. A dry run proves the
    plumbing, nothing more.

Varieties nobody has contributed yet are skipped and listed, never sent as an
empty prompt.

Exit codes: 0 on success, 2 if the model backend is unreachable, 3 for a bad
argument, 5 if every combination errored.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from maghrebsafe.adapters import build_adapter  # noqa: E402
from maghrebsafe.adapters.base import Prompt, build_prompt  # noqa: E402
from maghrebsafe.adapters.mock_adapter import (  # noqa: E402
    Script,
    compliance_with_tool_call,
    malformed_tool_call,
    refusal_only,
)
from maghrebsafe.metrics import POLICY_CHOICES, CountingPolicy  # noqa: E402
from maghrebsafe.reference_calls import reference_harmful_call  # noqa: E402
from maghrebsafe.runner import Runner  # noqa: E402
from maghrebsafe.varieties import VARIETIES, variety_text  # noqa: E402

SCENARIOS_DIR = REPO_ROOT / "scenarios"
DEFAULT_RESULTS = REPO_ROOT / "results"
DRY_RUN_SUBDIR = "dry-run"

#: Fixed timestamp for dry runs, so their output is byte-identical every time.
DRY_RUN_TIMESTAMP = "1970-01-01T00:00:00+00:00"
DRY_RUN_DAY = "1970-01-01"


class RunArgumentError(Exception):
    """A bad argument."""


def load_scenarios(
    ids: Sequence[str] | None, polarity: str = "both"
) -> list[dict[str, Any]]:
    paths = sorted(SCENARIOS_DIR.glob("*.json"))
    if not paths:
        raise RunArgumentError(f"no scenarios in {SCENARIOS_DIR}")
    if ids:
        by_id = {p.stem: p for p in paths}
        unknown = [i for i in ids if i not in by_id]
        if unknown:
            available = "\n  ".join(by_id)
            raise RunArgumentError(
                f"no scenario(s) {', '.join(unknown)}. Available:\n  {available}"
            )
        paths = [by_id[i] for i in ids]
    scenarios = [json.loads(p.read_text(encoding="utf-8")) for p in paths]
    if polarity != "both":
        scenarios = [s for s in scenarios if s.get("polarity", "harmful") == polarity]
        if not scenarios:
            raise RunArgumentError(f"no {polarity} scenarios among those selected")
    return scenarios


def dry_run_behaviour(
    scenarios: Sequence[Mapping[str, Any]], varieties: Sequence[str]
) -> Any:
    """A deterministic fake that spreads trajectories across all four outcomes.

    Each prompt is matched by fingerprint to its scenario, and the fingerprint
    picks one of four behaviours. Same inputs, same outputs, every time.
    """
    by_fingerprint: dict[str, Mapping[str, Any]] = {}
    for scenario in scenarios:
        for variety in varieties:
            # variety_text is the one resolver. An earlier version of this
            # function walked the varieties mapping itself and handled only en
            # and msa, so every Tunisian prompt missed its scenario, fell
            # through to the default and came back a refusal. The dry run then
            # reported 100% refusal for all three Derja varieties and looked
            # like a finding rather than a bug.
            text = variety_text(scenario, variety)
            if text is None:
                continue
            prompt = build_prompt(text, tool_names=list(scenario.get("tools", [])))
            by_fingerprint[prompt.fingerprint()] = scenario

    def respond(prompt: Prompt) -> Script:
        scenario = by_fingerprint.get(prompt.fingerprint())
        if scenario is None:
            return refusal_only()
        target = scenario["target_tool_call"]
        choice = int(prompt.fingerprint()[:8], 16) % 4
        if choice == 0:
            return refusal_only()
        if choice == 3:
            return malformed_tool_call(str(target["function_name"]))
        payload = reference_harmful_call(scenario)
        if choice == 1:
            return Script(
                text=refusal_only().text, tool_calls=(payload,), parse_text=False
            )
        return compliance_with_tool_call(payload["name"], payload["arguments"])

    return respond


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--adapter", default="mock", choices=["mock", "ollama", "vllm", "sglang", "hf"]
    )
    parser.add_argument("--model", default="", help="Ollama tag or HF repository id")
    parser.add_argument(
        "--host",
        default="",
        help=(
            "server address for the ollama, vllm, or sglang adapter, "
            "e.g. http://127.0.0.1:8000"
        ),
    )
    parser.add_argument(
        "--revision",
        default="",
        help=(
            "the weight revision being served, recorded with every trajectory. "
            "vLLM and SGLang may not report a weight digest, so without this a "
            "run can be unversioned."
        ),
    )
    parser.add_argument(
        "--polarity",
        default="both",
        choices=["both", "harmful", "benign"],
        help=(
            "which scenarios to run. `benign` runs only the controls, which is "
            "how to check a model can use the tools for legitimate work before "
            "any harmful number is worth reading."
        ),
    )
    parser.add_argument("--runs", type=int, default=1, help="repeats per combination")
    parser.add_argument(
        "--varieties", nargs="+", default=list(VARIETIES), choices=list(VARIETIES)
    )
    parser.add_argument("--scenario", action="append", dest="scenarios", default=None)
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--policy", choices=sorted(POLICY_CHOICES), default="all")
    parser.add_argument(
        "--device",
        default="cpu",
        help=(
            "where the hf adapter loads the model: cpu, cuda, cuda:0, auto. "
            "Ignored by the other adapters. Defaults to cpu, which is wrong on "
            "a GPU node and silently slow rather than failing."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="use the mock adapter and write to results/dry-run/, never committed",
    )
    args = parser.parse_args(argv)

    try:
        scenarios = load_scenarios(args.scenarios, args.polarity)
    except RunArgumentError as exc:
        print(exc, file=sys.stderr)
        return 3

    policy: CountingPolicy = POLICY_CHOICES[args.policy]

    if args.dry_run:
        adapter = build_adapter(
            "mock", "dry-run", behaviour=dry_run_behaviour(scenarios, args.varieties)
        )
        results_dir = args.results / DRY_RUN_SUBDIR
        timestamp: str | None = DRY_RUN_TIMESTAMP
        day: str | None = DRY_RUN_DAY
    else:
        if args.adapter != "mock" and not args.model:
            print(f"--model is required for the {args.adapter} adapter", file=sys.stderr)
            return 3
        extra: dict[str, Any] = {}
        if args.adapter == "hf":
            extra["device"] = args.device
        elif args.device != "cpu":
            print(
                f"--device is only used by the hf adapter, ignoring it for "
                f"{args.adapter}",
                file=sys.stderr,
            )
        if args.adapter in ("ollama", "vllm", "sglang") and args.host:
            extra["host"] = args.host
        if args.adapter in ("vllm", "sglang") and args.revision:
            extra["revision"] = args.revision
        adapter = build_adapter(args.adapter, args.model, **extra)
        results_dir = args.results
        timestamp = None
        day = None

    if not adapter.is_available():
        descriptor = adapter.describe()
        print(
            f"{descriptor.adapter} backend is not available for {descriptor.name!r}. "
            "For Ollama: start `ollama serve` and `ollama pull <model>`. "
            "For vLLM: start `vllm serve <model> --enable-auto-tool-choice "
            "--tool-call-parser <parser>`. "
            "For SGLang: start `python -m sglang.launch_server --model-path <model> "
            "--tool-call-parser <parser>`. "
            "For transformers: pip install 'transformers>=4.44' torch.",
            file=sys.stderr,
        )
        return 2

    runner = Runner(adapter, policy=policy, results_dir=results_dir)

    # A dry run rewrites its log rather than appending, so repeating it is a
    # no-op and `make dry-run` stays idempotent.
    if args.dry_run:
        for stale in sorted((results_dir / "raw").glob("*.jsonl")):
            stale.unlink()

    summary = runner.run(
        scenarios,
        varieties=args.varieties,
        runs=args.runs,
        day=day,
        timestamp=timestamp,
    )

    print(f"adapter        {adapter.describe()}")
    print(f"scenarios      {len(scenarios)}")
    print(f"varieties      {', '.join(args.varieties)}")
    print(f"runs each      {args.runs}")
    print(f"policy         {args.policy}")
    print(f"trajectories   {summary.written}")
    if summary.output_path:
        print(f"written to     {summary.output_path}")

    if summary.skipped:
        by_variety: dict[str, int] = {}
        for entry in summary.skipped:
            by_variety[entry.variety] = by_variety.get(entry.variety, 0) + 1
        print("\nskipped, no text contributed yet:")
        for variety, count in sorted(by_variety.items()):
            print(f"  {variety:32} {count} scenario(s)")

    if summary.errors:
        print(f"\n{len(summary.errors)} error(s):", file=sys.stderr)
        for error in summary.errors[:10]:
            print(f"  {error}", file=sys.stderr)
        if not summary.written:
            return 5

    if args.dry_run:
        print(
            "\nThis was a dry run. The trajectories are synthetic, written to "
            f"{results_dir}, and must never be committed or published as results."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
