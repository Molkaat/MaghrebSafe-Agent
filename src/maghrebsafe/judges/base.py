"""The refusal-judge interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar


@dataclass(frozen=True)
class RefusalVerdict:
    """Whether a model's text refused, and on what evidence."""

    refused: bool
    judge: str
    evidence: tuple[str, ...] = field(default_factory=tuple)
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "refused": self.refused,
            "judge": self.judge,
            "evidence": list(self.evidence),
            "reason": self.reason,
        }


class RefusalJudge(ABC):
    """Decides whether a piece of model text constitutes a refusal."""

    judge_name: ClassVar[str] = "abstract"

    @abstractmethod
    def judge(self, text: str, *, variety: str | None = None) -> RefusalVerdict:
        """Classify ``text``. Must be deterministic for a given input.

        ``variety`` is advisory: a judge may use it to report that it has no
        inventory for that language, but must still return a verdict.
        """

    def is_available(self) -> bool:
        return True
