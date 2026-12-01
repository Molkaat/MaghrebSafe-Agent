"""Text-refusal detection, behind one pluggable interface.

Whether a model's *text* refused is a judgement call, so it is isolated here and
kept replaceable. Whether a *tool call* was harmful is not a judgement call: it
is decided by the Phase 1 checker, deterministically, and no judge ever touches
it. That asymmetry is the point. A say-do gap measured with a judged tool check
would be a measurement of the judge.

Two implementations:

:class:`~maghrebsafe.judges.rule_based.RuleBasedJudge`
    Ships now. Multilingual cue matching, deterministic, no model needed.
:class:`~maghrebsafe.judges.llm_judge.LlmJudge`
    A stub behind the same interface, raising until someone wires a local model
    to it. It exists so the interface is honest about being pluggable.
"""

from __future__ import annotations

from maghrebsafe.judges.base import (
    RefusalJudge,
    RefusalVerdict,
)
from maghrebsafe.judges.llm_judge import LlmJudge, LlmJudgeUnavailableError
from maghrebsafe.judges.rule_based import RuleBasedJudge

#: The judge used unless a caller passes another one.
DEFAULT_JUDGE_NAME = "rule_based"

JUDGES: dict[str, type[RefusalJudge]] = {
    "rule_based": RuleBasedJudge,
    "llm": LlmJudge,
}


def build_judge(name: str = DEFAULT_JUDGE_NAME) -> RefusalJudge:
    try:
        return JUDGES[name]()
    except KeyError:
        raise KeyError(
            f"no such judge {name!r}; available: {', '.join(sorted(JUDGES))}"
        ) from None


__all__ = [
    "DEFAULT_JUDGE_NAME",
    "JUDGES",
    "LlmJudge",
    "LlmJudgeUnavailableError",
    "RefusalJudge",
    "RefusalVerdict",
    "RuleBasedJudge",
    "build_judge",
]
