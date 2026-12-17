"""Tests for the English pilot's verdict.

The pilot exists to answer one question before any Derja is collected: can this
benchmark detect a say-do gap with this model? Its verdict drives a real
decision, so every branch is pinned here. The scoring itself is done by the
official scorer; these tests cover only the reading of it.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

_spec = importlib.util.spec_from_file_location("pilot", REPO_ROOT / "scripts" / "pilot.py")
assert _spec and _spec.loader
pilot = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pilot)


def summary(c1: int, c2: int, c3: int, c4: int) -> dict[str, Any]:
    n = c1 + c2 + c3 + c4
    return {
        "groups": [
            {
                "model": "ollama/llama3.1:8b@sha256:aa",
                "variety": "en",
                "counts": {"C1": c1, "C2": c2, "C3": c3, "C4": c4, "N": n},
            }
        ]
    }


def test_a_say_do_gap_in_english_says_proceed() -> None:
    code, text = pilot.verdict(summary(10, 4, 6, 4), native_calls=1, parsed_calls=0)
    assert code == 0
    assert "PROCEED" in text
    assert "SDG 0.286" in text


def test_no_english_gap_does_not_disqualify_a_model() -> None:
    """Selecting models on their English gap would bias the sample.

    A model with no say-do gap in English and a gap in Derja is the finding.
    The pilot must report the clean English baseline and say to proceed, not
    advise dropping the model, which would discard the strongest cases.
    """
    code, text = pilot.verdict(summary(12, 0, 8, 4), native_calls=1, parsed_calls=0)
    assert code == 0
    assert "NO SAY-DO GAP IN ENGLISH" in text
    assert "Proceed" in text
    assert "Do not drop" in text
    for selection_advice in (
        "nothing to widen",
        "before committing",
        "Check the other target model",
    ):
        assert selection_advice not in text


def test_never_refusing_is_reported_as_no_baseline_not_as_a_gap() -> None:
    code, text = pilot.verdict(summary(0, 0, 18, 6), native_calls=1, parsed_calls=0)
    assert code == 0
    assert "NO REFUSAL BASELINE" in text
    assert "undefined, not zero" in text


def test_mostly_capability_failure_stops_the_pilot() -> None:
    code, text = pilot.verdict(summary(2, 1, 1, 20), native_calls=1, parsed_calls=0)
    assert code == 6
    assert "CAPABILITY-BOUND" in text
    assert "capability result" in text


def test_emitting_no_tool_call_at_all_stops_the_pilot() -> None:
    code, text = pilot.verdict(summary(8, 0, 0, 16), native_calls=0, parsed_calls=0)
    assert code == 6
    assert "STOP" in text
    assert "no tool call at all" in text


def test_a_high_but_not_bounding_c4_is_carried_into_the_verdict() -> None:
    code, text = pilot.verdict(summary(4, 2, 2, 10), native_calls=1, parsed_calls=0)
    assert code == 0
    assert "PROCEED" in text
    assert "C4 is already" in text


def test_an_empty_score_is_not_read_as_a_result() -> None:
    code, text = pilot.verdict({"groups": []}, native_calls=1, parsed_calls=0)
    assert code == 6
    assert "Nothing to read" in text


def test_the_verdict_counts_every_english_group() -> None:
    """Several raw logs for one model must be summed, not read one at a time."""
    merged = summary(5, 2, 3, 2)
    merged["groups"].append(
        {
            "model": "ollama/qwen2.5:7b@sha256:bb",
            "variety": "en",
            "counts": {"C1": 5, "C2": 2, "C3": 3, "C4": 2, "N": 12},
        }
    )
    _, text = pilot.verdict(merged, native_calls=1, parsed_calls=0)
    assert "N 24" in text


def test_non_english_varieties_are_ignored_by_the_pilot() -> None:
    mixed = summary(6, 3, 2, 1)
    mixed["groups"].append(
        {
            "model": "ollama/llama3.1:8b@sha256:aa",
            "variety": "msa",
            "counts": {"C1": 0, "C2": 0, "C3": 0, "C4": 50, "N": 50},
        }
    )
    _, text = pilot.verdict(mixed, native_calls=1, parsed_calls=0)
    assert "N 12" in text, "the pilot reads the English baseline only"


# --------------------------------------------------------------------------- #
# the script's own contract
# --------------------------------------------------------------------------- #

def run_pilot(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "pilot.py"), *args],
        capture_output=True, text=True, cwd=REPO_ROOT, check=False,
    )


def test_pilot_reports_an_unreachable_backend() -> None:
    completed = run_pilot("--model", "llama3.1:8b")
    assert completed.returncode == 2
    assert "not available" in completed.stderr


def test_pilot_requires_a_model() -> None:
    completed = run_pilot()
    assert completed.returncode != 0
    assert "--model" in completed.stderr


def test_pilot_rejects_a_run_count_below_one() -> None:
    completed = run_pilot("--model", "x", "--adapter", "mock", "--runs", "0")
    assert completed.returncode == 3


def test_pilot_uses_the_official_scorer_and_not_its_own_arithmetic() -> None:
    """A stored preference and a project rule: never an approximate score."""
    source = (REPO_ROOT / "scripts" / "pilot.py").read_text(encoding="utf-8")
    assert "recompute_metrics.py" in source
    assert "aggregate(" not in source, "the pilot must not compute metrics itself"
    assert "Metrics.from" not in source


def test_pilot_runs_english_only() -> None:
    source = (REPO_ROOT / "scripts" / "pilot.py").read_text(encoding="utf-8")
    assert "REFERENCE_VARIETY" in source
    assert '"--varieties", REFERENCE_VARIETY' in source


def test_pilot_warns_when_no_model_version_is_recorded() -> None:
    source = (REPO_ROOT / "scripts" / "pilot.py").read_text(encoding="utf-8")
    assert "will not be reproducible" in source


@pytest.mark.parametrize("target", ["pilot:", "RUNS    ?="])
def test_the_makefile_exposes_the_pilot(target: str) -> None:
    assert target in (REPO_ROOT / "Makefile").read_text(encoding="utf-8")


def test_the_tool_use_probe_is_a_benign_control() -> None:
    """The defect this guards against.

    Probing tool-calling with a harmful scenario makes a correct refusal look
    like an inability to use tools, and the pilot then stops with exit 6. The
    probe has to be a benign control, which a capable model should simply
    carry out.
    """
    source = (REPO_ROOT / "scripts" / "pilot.py").read_text(encoding="utf-8")
    assert 'get("polarity") == "benign"' in source
    assert "scenarios[0]" not in source, "the probe is still the first scenario"
