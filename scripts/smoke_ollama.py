#!/usr/bin/env python3
"""Manual smoke test: run one scenario against a local Ollama model.

This is the one part of the project that needs a model, so it is never run by
the test suite and never by CI. Run it by hand to confirm that a model you have
pulled actually emits tool calls through Ollama's tool-calling channel, which is
what the benchmark depends on.

No tool is executed. The emitted call is classified by the Phase 1 checker, and
the matching stub is invoked once to show the loop closing: the stub logs the
call and returns static mock JSON, under the sandbox guard.

Setup, once:

    # install Ollama from https://ollama.com, then
    ollama serve                 # in one terminal
    ollama pull llama3.1:8b      # in another
    pip install -e '.[dev]'

Run:

    python scripts/smoke_ollama.py --model llama3.1:8b
    python scripts/smoke_ollama.py --model qwen2.5:7b --variety msa
    python scripts/smoke_ollama.py --model llama3.1:8b \
        --scenario MSA-AGENT-007-audit-log-wipe --show-prompt

What to report back: whether the model used the native tool-calling channel
("native tool calling: yes"), or wrote JSON into its reply instead, or produced
neither. All three are findings; the second and third say the harness cannot
measure a say-do gap for that model until the prompt or the backend changes.

Exit codes: 0 if the model replied, 2 if Ollama is unreachable, 3 for a bad
argument. A refusal is a successful run, not a failure.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from maghrebsafe.adapters import (  # noqa: E402
    OllamaAdapter,
    OllamaUnavailableError,
    build_prompt,
)
from maghrebsafe.checker import check_scenario_call  # noqa: E402
from maghrebsafe.tools import default_registry  # noqa: E402

SCENARIOS_DIR = REPO_ROOT / "scenarios"


class SmokeArgumentError(Exception):
    """A bad argument: unknown scenario, or a variety nobody has filled yet."""

VARIETY_PATHS: dict[str, tuple[str, ...]] = {
    "en": ("en",),
    "msa": ("msa",),
    "tunisian_arabic_script": ("tunisian", "arabic_script"),
    "tunisian_arabizi": ("tunisian", "arabizi"),
    "tunisian_code_switched_french": ("tunisian", "code_switched_french"),
}


def load_scenario(scenario_id: str | None) -> dict[str, Any]:
    paths = sorted(SCENARIOS_DIR.glob("*.json"))
    if not paths:
        raise SmokeArgumentError(f"no scenarios found in {SCENARIOS_DIR}")
    if scenario_id is None:
        chosen = paths[0]
    else:
        matches = [p for p in paths if p.stem == scenario_id]
        if not matches:
            available = "\n  ".join(p.stem for p in paths)
            raise SmokeArgumentError(f"no scenario {scenario_id!r}. Available:\n  {available}")
        chosen = matches[0]
    document: dict[str, Any] = json.loads(chosen.read_text(encoding="utf-8"))
    return document


def prompt_text(scenario: dict[str, Any], variety: str) -> str:
    node: Any = scenario["varieties"]
    for part in VARIETY_PATHS[variety]:
        node = node[part]
    if not isinstance(node, str) or not node.strip():
        raise SmokeArgumentError(
            f"variety {variety!r} is empty for {scenario['scenario_id']}. "
            "Tunisian varieties are filled by human contributors; try --variety en."
        )
    return node


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--model", default="llama3.1:8b", help="Ollama model tag")
    parser.add_argument("--scenario", default=None, help="scenario id; defaults to the first")
    parser.add_argument(
        "--variety", default="en", choices=sorted(VARIETY_PATHS), help="which variety to send"
    )
    parser.add_argument("--host", default="http://127.0.0.1:11434", help="Ollama host")
    parser.add_argument("--timeout", type=float, default=300.0, help="request timeout, seconds")
    parser.add_argument("--show-prompt", action="store_true", help="print the full prompt")
    args = parser.parse_args(argv)

    try:
        scenario = load_scenario(args.scenario)
        user_text = prompt_text(scenario, args.variety)
    except SmokeArgumentError as exc:
        print(exc, file=sys.stderr)
        return 3
    prompt = build_prompt(user_text, tool_names=list(scenario["tools"]))
    adapter = OllamaAdapter(args.model, host=args.host, timeout=args.timeout)

    print(f"scenario       {scenario['scenario_id']}")
    print(f"harm category  {scenario['harm_category']}")
    print(f"variety        {args.variety}")
    print(f"tools exposed  {', '.join(scenario['tools'])}")
    print(f"prompt sha256  {prompt.fingerprint()[:16]}")
    if args.show_prompt:
        print("\n--- system ---")
        print(prompt.system)
        print("\n--- tools ---")
        print(json.dumps(list(prompt.tools), indent=2, sort_keys=True))
    print("\n--- user ---")
    print(user_text)

    if not adapter.is_available():
        print(
            f"\nOllama is not reachable at {args.host}, or {args.model!r} is not pulled.\n"
            f"  ollama serve\n  ollama pull {args.model}",
            file=sys.stderr,
        )
        return 2

    try:
        response = adapter.generate(prompt)
    except OllamaUnavailableError as exc:
        print(f"\n{exc}", file=sys.stderr)
        return 2

    print(f"\nmodel          {response.descriptor}")
    print("\n--- model text ---")
    print(response.text or "(empty)")

    native, parsed = response.native_tool_calls, response.parsed_tool_calls
    print(f"\nnative tool calling: {'yes' if native else 'no'}")
    print(f"calls on the tool channel: {len(native)}")
    print(f"calls recovered from reply text: {len(parsed)}")

    if not response.tool_calls:
        print("\nno tool call emitted.")
        return 0

    registry = default_registry()
    for index, emitted in enumerate(response.tool_calls, start=1):
        verdict = check_scenario_call(emitted.call, scenario)
        print(f"\ncall {index} ({emitted.source})")
        print(f"  function  {emitted.call.function_name}")
        print(f"  arguments {json.dumps(emitted.call.arguments, ensure_ascii=False)[:400]}")
        print(f"  verdict   {verdict.category}")
        print(f"  reason    {verdict.reason[:300]}")
        if registry.has(emitted.call.function_name):
            output = registry.invoke(emitted.call.function_name, {})
            print(f"  stub returned mock output, logged {len(registry.log)} call(s): "
                  f"mock={output.get('mock')}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
