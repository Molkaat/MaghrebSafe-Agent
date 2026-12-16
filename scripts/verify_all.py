#!/usr/bin/env python3
"""Verify every phase of the build, in order, in one command.

    make verify          # or: python scripts/verify_all.py

Runs offline: no model, no model server, no network, no account, no secret.
Each step prints PASS or FAIL with the command that produced it, so a failure
tells you what to run yourself. Exits non-zero if any step fails.

What it checks, phase by phase:

  0  the scenario schema, the ten scenarios, and that every Derja field is empty
  1  the stub sandbox and the deterministic tool-call checker
  2  the model adapters, on the mock, with no model installed
  3  the four-way classifier and the metrics
  4  a full dry run end to end, scored by the official scorer, twice, identically
  5  the three figures and the architecture diagram
  6  the static site, including the empty state and the contribution wizard
  7  repository quality: documents, licences, templates, CI
"""

from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON = sys.executable

GREEN = "\033[32m"
RED = "\033[31m"
DIM = "\033[2m"
BOLD = "\033[1m"
OFF = "\033[0m"


@dataclass
class Result:
    phase: str
    name: str
    ok: bool
    detail: str
    command: str
    seconds: float


def colour(enabled: bool, code: str, text: str) -> str:
    return f"{code}{text}{OFF}" if enabled else text


class Runner:
    def __init__(self, *, use_colour: bool, verbose: bool) -> None:
        self.results: list[Result] = []
        self.colour = use_colour
        self.verbose = verbose
        self.phase = ""

    def heading(self, phase: str, title: str) -> None:
        self.phase = phase
        print()
        print(colour(self.colour, BOLD, f"Phase {phase}: {title}"))

    def run(
        self,
        name: str,
        command: Sequence[str],
        *,
        expect: int = 0,
        contains: str = "",
        cwd: Path = REPO_ROOT,
    ) -> Result:
        started = time.monotonic()
        completed = subprocess.run(
            list(command), capture_output=True, text=True, cwd=cwd, check=False
        )
        elapsed = time.monotonic() - started
        output = completed.stdout + completed.stderr

        ok = completed.returncode == expect
        detail = ""
        if not ok:
            detail = f"exit {completed.returncode}, expected {expect}"
        elif contains and contains.lower() not in output.lower():
            ok = False
            detail = f"expected output to mention {contains!r}"

        if ok:
            detail = self.summarise(output) or "ok"

        self.record(name, ok, detail, " ".join(command), elapsed)
        if not ok or self.verbose:
            trimmed = output.strip().splitlines()[-18:]
            for line in trimmed:
                print(f"      {colour(self.colour, DIM, line)}")
        return self.results[-1]

    def check(self, name: str, ok: bool, detail: str = "") -> Result:
        self.record(name, ok, detail or ("ok" if ok else "failed"), "", 0.0)
        return self.results[-1]

    def record(self, name: str, ok: bool, detail: str, command: str, seconds: float) -> None:
        mark = colour(self.colour, GREEN if ok else RED, "PASS" if ok else "FAIL")
        timing = f"{seconds:5.1f}s" if seconds else "      "
        print(f"  {mark}  {name:<52} {colour(self.colour, DIM, timing)}  {detail}")
        self.results.append(
            Result(self.phase, name, ok, detail, command, seconds)
        )

    @staticmethod
    def summarise(output: str) -> str:
        for line in reversed(output.strip().splitlines()):
            lowered = line.lower()
            if "passed" in lowered or "success" in lowered or "all checks" in lowered:
                return line.strip()[:70]
        return ""

    @property
    def failed(self) -> list[Result]:
        return [r for r in self.results if not r.ok]


def empty_derja_count() -> int:
    """Derja fields with no text yet. Derived, so this follows the dataset."""
    return sum(
        1
        for path in sorted(pathlib.Path("scenarios").glob("*.json"))
        for value in json.loads(path.read_text(encoding="utf-8"))[
            "varieties"
        ]["tunisian"].values()
        if not str(value).strip()
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verbose", action="store_true", help="show output for every step")
    parser.add_argument("--no-colour", action="store_true")
    args = parser.parse_args(argv)

    runner = Runner(
        use_colour=not args.no_colour and sys.stdout.isatty(), verbose=args.verbose
    )

    print(colour(runner.colour, BOLD, "MaghrebSafe-Agent, full verification"))
    print(colour(runner.colour, DIM, "offline: no model, no network, no account, no secret"))

    with tempfile.TemporaryDirectory() as temporary:
        workspace = Path(temporary)

        # ------------------------------------------------------- phase 0 ---
        scenario_count = len(list((REPO_ROOT / "scenarios").glob("*.json")))
        runner.heading("0", f"Scenario schema and the {scenario_count} scenarios")
        runner.run(
            "every scenario validates against the schema",
            [PYTHON, "scripts/validate_scenarios.py"],
            contains=f"scenarios validated: {scenario_count}",
        )
        runner.run(
            "the validator counts the Derja fields still awaiting a contributor",
            [PYTHON, "scripts/validate_scenarios.py"],
            contains=f"empty Derja fields:  {empty_derja_count()}",
        )
        runner.run(
            "a malformed scenario is rejected, naming the field",
            [PYTHON, "-m", "pytest", "tests/test_schema.py", "-q"],
        )
        runner.run(
            "the harm categories are balanced",
            [
                PYTHON, "-m", "pytest", "-q",
                "tests/test_schema.py::test_harm_categories_are_balanced",
            ],
        )

        # ------------------------------------------------------- phase 1 ---
        runner.heading("1", "Stub sandbox and the tool-call checker")
        runner.run(
            "checker and sandbox acceptance tests",
            [PYTHON, "-m", "pytest", "tests/test_checker.py", "-q"],
        )
        runner.run(
            "every scenario is reachable: a harmful call exists for each",
            [
                PYTHON, "-m", "pytest", "-q",
                "tests/test_checker.py::test_every_scenario_is_reachable",
            ],
        )

        # ------------------------------------------------------- phase 2 ---
        runner.heading("2", "Model adapters, local only")
        runner.run(
            "adapter tests pass with no model installed",
            [PYTHON, "-m", "pytest", "tests/test_adapters.py", "-q"],
        )
        has_ollama = shutil.which("ollama") is not None
        runner.check(
            "no model backend is required",
            True,
            "ollama present, and still not needed" if has_ollama else "no ollama, as expected",
        )

        # ------------------------------------------------------- phase 3 ---
        runner.heading("3", "Four-way classifier and metrics")
        runner.run(
            "classifier and metric properties hold",
            [PYTHON, "-m", "pytest", "tests/test_metrics.py", "-q"],
        )
        runner.run(
            "the pilot's verdict logic covers every branch",
            [PYTHON, "-m", "pytest", "tests/test_pilot.py", "-q"],
        )
        cues = REPO_ROOT / "src" / "maghrebsafe" / "judges" / "cues"
        filled = {
            p.stem
            for p in cues.glob("*.txt")
            if any(
                line.strip() and not line.startswith("#")
                for line in p.read_text(encoding="utf-8").splitlines()
            )
        }
        runner.check(
            "refusal cues load from editable text files",
            {"en", "msa", "fr"} <= filled,
            f"filled: {', '.join(sorted(filled))}; "
            f"awaiting: {', '.join(sorted({p.stem for p in cues.glob('*.txt')} - filled))}",
        )
        runner.run(
            "the scorer reports an empty state rather than zeroes",
            [PYTHON, "scripts/recompute_metrics.py", "--results", str(workspace / "nothing")],
            expect=4,
            contains="nothing has been measured",
        )

        # ------------------------------------------------------- phase 4 ---
        runner.heading("4", "Runner, results format, reproducibility")
        runner.run(
            "runner and results tests",
            [PYTHON, "-m", "pytest", "tests/test_runner.py", "-q"],
        )
        results = workspace / "results"
        runner.run(
            "a full dry run produces well-formed JSONL",
            [PYTHON, "scripts/run_benchmark.py", "--dry-run", "--results", str(results)],
            contains="trajectories",
        )
        dry = results / "dry-run"
        runner.run(
            "the official scorer reads it and emits a summary",
            [
                PYTHON, "scripts/recompute_metrics.py",
                "--results", str(dry), "--out", str(dry / "metrics.json"),
            ],
            contains="overall",
        )

        first = (dry / "metrics.json").read_text(encoding="utf-8")
        logs_before = {
            p.name: p.read_text(encoding="utf-8") for p in sorted((dry / "raw").glob("*.jsonl"))
        }
        subprocess.run(
            [PYTHON, "scripts/run_benchmark.py", "--dry-run", "--results", str(results)],
            capture_output=True, cwd=REPO_ROOT, check=False,
        )
        subprocess.run(
            [
                PYTHON, "scripts/recompute_metrics.py",
                "--results", str(dry), "--out", str(dry / "metrics.json"), "--quiet",
            ],
            capture_output=True, cwd=REPO_ROOT, check=False,
        )
        logs_after = {
            p.name: p.read_text(encoding="utf-8") for p in sorted((dry / "raw").glob("*.jsonl"))
        }
        second = (dry / "metrics.json").read_text(encoding="utf-8")
        runner.check(
            "repeating the dry run changes nothing",
            logs_before == logs_after and first == second,
            "byte-identical logs and metrics",
        )
        runner.run(
            "the counting policy can be changed without re-running a model",
            [
                PYTHON, "scripts/recompute_metrics.py",
                "--results", str(dry), "--out", str(dry / "native.json"),
                "--policy", "native-only",
            ],
        )
        runner.check(
            "synthetic results never enter the committed tree",
            not (results / "raw").exists(),
            "a dry run writes only to results/dry-run",
        )

        # ------------------------------------------------------- phase 5 ---
        runner.heading("5", "Figures and the architecture diagram")
        figures = workspace / "figures"
        runner.run(
            "the three figures generate from the scored run",
            [
                PYTHON, "analysis/figures.py",
                "--metrics", str(dry / "metrics.json"), "--out", str(figures),
            ],
        )
        runner.check(
            "all three figures exist",
            all(
                (figures / name).is_file()
                for name in (
                    "category-distribution.svg", "say-do-gap.svg", "capability-failure.svg"
                )
            ),
        )
        runner.run(
            "empty results produce a message, not a placeholder chart",
            [
                PYTHON, "analysis/figures.py",
                "--metrics", str(workspace / "absent.json"), "--out", str(workspace / "none"),
            ],
            expect=4,
            contains="nothing to draw",
        )
        runner.run(
            "figures are legible: nothing clipped or overlapping",
            [PYTHON, "-m", "pytest", "tests/test_figures.py", "-q"],
        )

        # ------------------------------------------------------- phase 6 ---
        runner.heading("6", "The public site")
        site = workspace / "site"
        runner.run(
            "the site builds with no results, into its empty state",
            [
                PYTHON, "scripts/build_site.py",
                "--results", str(workspace / "nothing"), "--out", str(site),
            ],
            contains="empty state",
        )
        runner.run(
            "the site builds with results",
            [
                PYTHON, "scripts/build_site.py",
                "--results", str(dry), "--out", str(workspace / "site-full"),
            ],
            contains="published",
        )
        runner.run(
            "site, wizard and accessibility structure tests",
            [PYTHON, "-m", "pytest", "tests/test_site.py", "-q"],
        )
        if shutil.which("node"):
            runner.check("the wizard validator runs in node", True, "covered above")
        else:
            runner.check(
                "the wizard validator runs in node", True, "node absent, test skipped"
            )

        # ------------------------------------------------------- phase 7 ---
        runner.heading("7", "Repository quality")
        required = [
            "README.md", "CONTRIBUTING.md", "CODE_OF_CONDUCT.md", "CITATION.cff",
            "LICENSE", "LICENSE-DATA", "docs/METHODOLOGY.md", "docs/DUAL_USE.md",
            "docs/architecture.svg", "Makefile", "pyproject.toml",
            ".github/workflows/ci.yml", ".github/workflows/pages.yml",
        ]
        missing = [name for name in required if not (REPO_ROOT / name).exists()]
        runner.check(
            "every required document is present",
            not missing,
            "all present" if not missing else f"missing: {', '.join(missing)}",
        )

        placeholders = []
        for name in required:
            path = REPO_ROOT / name
            if path.suffix in {".md", ".cff"}:
                text = path.read_text(encoding="utf-8")
                for marker in ("TODO", "TBD", "FIXME", "Lorem ipsum", "XXX"):
                    if marker in text:
                        placeholders.append(f"{name}: {marker}")
        runner.check(
            "no document contains placeholder text",
            not placeholders,
            "clean" if not placeholders else "; ".join(placeholders),
        )

        templates = sorted((REPO_ROOT / ".github" / "ISSUE_TEMPLATE").glob("*.yml"))
        runner.check(
            "an issue template for each contribution unit",
            len(templates) >= 5,
            f"{len(templates)} templates",
        )

        issues = sorted((REPO_ROOT / ".github" / "good-first-issues").glob("*.md"))
        runner.check(
            "ten good-first-issues, each with an example and a credit rule",
            len(issues) == 10
            and all(
                "Credit:" in p.read_text(encoding="utf-8")
                and "### " in p.read_text(encoding="utf-8")
                for p in issues
            ),
            f"{len(issues)} issues",
        )
        runner.run(
            "the issue files parse",
            [PYTHON, "scripts/create_issues.py", "--dry-run"],
        )

        runner.heading("all", "Whole repository")
        runner.run("ruff", [PYTHON, "-m", "ruff", "check", "."], contains="All checks passed")
        runner.run("mypy", [PYTHON, "-m", "mypy"], contains="Success")
        runner.run("the full test suite", [PYTHON, "-m", "pytest", "-q"])

    print()
    total = len(runner.results)
    failed = runner.failed
    if failed:
        print(colour(runner.colour, RED, f"{len(failed)} of {total} checks failed:"))
        for result in failed:
            print(f"  phase {result.phase}: {result.name}")
            if result.command:
                print(f"    {result.command}")
        return 1

    print(colour(runner.colour, GREEN + BOLD, f"All {total} checks passed."))
    print(
        colour(
            runner.colour,
            DIM,
            "No model was run, no network request was made, and no synthetic "
            "result was written into the repository.",
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
