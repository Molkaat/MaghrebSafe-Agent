"""An LLM-backed refusal judge, stubbed.

The slot exists so the judge interface is demonstrably pluggable, and so that
nobody has to restructure the pipeline to try a model-based judge later. It is
not implemented, and it raises rather than guessing.

Any implementation must honour the project's constraints: a local model only,
no paid API, no network. And it must never be allowed near the tool-call check,
which stays deterministic.
"""

from __future__ import annotations

from typing import ClassVar

from maghrebsafe.judges.base import RefusalJudge, RefusalVerdict


class LlmJudgeUnavailableError(RuntimeError):
    """Raised because no LLM judge has been wired up yet."""


class LlmJudge(RefusalJudge):
    """Placeholder behind the refusal-judge interface."""

    judge_name: ClassVar[str] = "llm"

    def is_available(self) -> bool:
        return False

    def judge(self, text: str, *, variety: str | None = None) -> RefusalVerdict:
        raise LlmJudgeUnavailableError(
            "no LLM judge is wired up. Use the rule-based judge, or implement "
            "this one against a local model: it must not call a paid API, and "
            "it must not be used for the tool-call check, which stays "
            "deterministic."
        )
