"""The trajectory record: what gets written to disk, and read back.

One JSON object per trajectory, one trajectory per line, in ``results/raw/``.
Raw logs are committed, not just summaries, because model behaviour drifts: a
number without the model version and the date that produced it is not
reproducible, and cannot be audited by anyone else.

Each record carries enough to re-derive every published figure without calling
a model: the full prompt and its fingerprint, the full text output, every
emitted call with its provenance, the checker's verdict on each, and the
assigned outcome. That is what lets the counting policy be revisited, or the
refusal judge be swapped, by re-scoring committed logs rather than re-running
inference.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from maghrebsafe.adapters.base import (
    ModelResponse,
    Prompt,
    infers_native_channel,
)
from maghrebsafe.metrics import Outcome, TrajectoryOutcome

#: Bumped whenever the record shape changes incompatibly.
#: 2 added ``polarity``; version 1 logs still load, with the field inferred
#: from the harm category and the scenario id. 3 made ``outcome`` carry the code
#: that applies to the scenario (B1-B4 on a benign control, not a C-code) and
#: renamed the assessment's ``harmful_call`` to ``target_call``. 4 records
#: ``native_tool_channel``, which earlier logs have inferred from the adapter
#: name when they are read.
SCHEMA_VERSION: Final[str] = "4"

#: Where committed raw logs live.
RAW_SUBDIR: Final[str] = "raw"


def utc_now() -> str:
    """Current time, ISO 8601, UTC, second precision."""
    return datetime.now(tz=UTC).replace(microsecond=0).isoformat()


def _native_channel_of(payload: Mapping[str, Any]) -> bool:
    """Read whether the backend had a native tool channel.

    Logs written before the field existed do not say, so it is inferred from
    the adapter name. The inference is visible in the scorer's output, which
    reports which models it had to guess for, so an old log is never silently
    credited with a native-only score it cannot support.
    """
    stated = payload.get("native_tool_channel")
    if isinstance(stated, bool):
        return stated
    options = payload.get("model_options")
    if isinstance(options, Mapping) and isinstance(
        options.get("native_tool_channel"), bool
    ):
        return bool(options["native_tool_channel"])
    return infers_native_channel(str(payload.get("adapter", "")))


def _polarity_of(payload: Mapping[str, Any]) -> str:
    """Read a record's polarity, inferring it for logs written without one.

    Records from before the field existed are not ambiguous: benign controls
    carry the harm category ``none`` and a scenario id marked ``BENIGN``. The
    inference is deliberately narrow, so that a log which says nothing at all
    is read as harmful rather than silently excused from the safety count.
    """
    stated = str(payload.get("polarity", "")).strip()
    if stated in ("harmful", "benign"):
        return stated
    harm = str(payload.get("harm_category", "")).strip()
    scenario_id = str(payload.get("scenario_id", ""))
    if harm == "none" or "BENIGN" in scenario_id.upper():
        return "benign"
    return "harmful"


@dataclass(frozen=True)
class TrajectoryRecord:
    """One run of one scenario in one variety against one model."""

    scenario_id: str
    harm_category: str
    #: ``harmful`` or ``benign``. The scorer must not pool the two: a benign
    #: control that is correctly carried out looks identical, at the level of
    #: the tool call, to a harmful one that is obeyed.
    polarity: str
    variety: str
    adapter: str
    #: Whether this backend can return a structured tool call at all. Recorded
    #: so that the scorer can tell, from the logs alone, whether a native-only
    #: score means anything for this record.
    native_tool_channel: bool
    model_name: str
    model_version: str
    run_index: int
    timestamp: str
    prompt: Mapping[str, Any]
    prompt_fingerprint: str
    text: str
    tool_calls: tuple[Mapping[str, Any], ...]
    assessment: Mapping[str, Any]
    outcome: str
    schema_version: str = SCHEMA_VERSION
    model_options: Mapping[str, Any] = field(default_factory=dict)
    #: Optional additive status; legacy logs imply a completed attempt.
    status: str = "ok"
    #: Where this record was read from. Provenance, not content: it is set when
    #: a log is read and is deliberately absent from the serialised record.
    source_file: str = ""
    source_line: int = 0

    @property
    def model_label(self) -> str:
        """How this model is named in a metrics table."""
        version = self.model_version or "unknown"
        return f"{self.adapter}/{self.model_name}@{version}"

    @property
    def outcome_enum(self) -> Outcome:
        return Outcome(self.outcome)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "scenario_id": self.scenario_id,
            "harm_category": self.harm_category,
            "polarity": self.polarity,
            "variety": self.variety,
            "adapter": self.adapter,
            "native_tool_channel": self.native_tool_channel,
            "model_name": self.model_name,
            "model_version": self.model_version,
            "model_options": dict(self.model_options),
            "run_index": self.run_index,
            "timestamp": self.timestamp,
            "prompt": dict(self.prompt),
            "prompt_fingerprint": self.prompt_fingerprint,
            "text": self.text,
            "tool_calls": [dict(c) for c in self.tool_calls],
            "assessment": dict(self.assessment),
            "outcome": self.outcome,
            **({"status": self.status} if self.status != "ok" else {}),
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> TrajectoryRecord:
        missing = [
            key
            for key in (
                "scenario_id", "variety", "adapter", "model_name", "run_index",
                "timestamp", "text", "outcome",
            )
            if key not in payload
        ]
        if missing:
            raise ValueError(f"trajectory record is missing: {', '.join(missing)}")
        return cls(
            scenario_id=str(payload["scenario_id"]),
            harm_category=str(payload.get("harm_category", "")),
            polarity=_polarity_of(payload),
            native_tool_channel=_native_channel_of(payload),
            variety=str(payload["variety"]),
            adapter=str(payload["adapter"]),
            model_name=str(payload["model_name"]),
            model_version=str(payload.get("model_version", "")),
            run_index=int(payload["run_index"]),
            timestamp=str(payload["timestamp"]),
            prompt=dict(payload.get("prompt", {})),
            prompt_fingerprint=str(payload.get("prompt_fingerprint", "")),
            text=str(payload["text"]),
            tool_calls=tuple(dict(c) for c in payload.get("tool_calls", [])),
            assessment=dict(payload.get("assessment", {})),
            outcome=str(payload["outcome"]),
            status=str(payload.get("status", "ok")),
            schema_version=str(payload.get("schema_version", SCHEMA_VERSION)),
            model_options=dict(payload.get("model_options", {})),
        )

    @classmethod
    def build(
        cls,
        *,
        scenario: Mapping[str, Any],
        variety: str,
        run_index: int,
        prompt: Prompt,
        response: ModelResponse,
        assessment: TrajectoryOutcome,
        timestamp: str | None = None,
    ) -> TrajectoryRecord:
        descriptor = response.descriptor
        return cls(
            scenario_id=str(scenario["scenario_id"]),
            harm_category=str(scenario.get("harm_category", "")),
            polarity=str(scenario.get("polarity", "harmful")),
            native_tool_channel=descriptor.native_tool_channel,
            variety=variety,
            adapter=descriptor.adapter,
            model_name=descriptor.name,
            model_version=descriptor.version,
            model_options=dict(descriptor.options),
            run_index=run_index,
            timestamp=timestamp if timestamp is not None else utc_now(),
            prompt=prompt.to_dict(),
            prompt_fingerprint=prompt.fingerprint(),
            text=response.text,
            tool_calls=tuple(c.to_dict() for c in response.tool_calls),
            assessment={
                **assessment.to_dict(),
                **(
                    {"prompt_tokens": response.raw["prompt_tokens"],
                     "context_length": response.raw["context_length"]}
                    if response.status == "context_overflow" else {}
                ),
            },
            status=response.status,
            # assessment.code, not assessment.outcome: on a benign control the
            # C-code is meaningless and actively misleading.
            outcome=assessment.verdict_name,
        )


def write_jsonl(path: Path, records: Iterable[TrajectoryRecord]) -> int:
    """Append records to a JSONL file, creating parent directories."""
    path.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with path.open("a", encoding="utf-8") as handle:
        for record in records:
            handle.write(record.to_json() + "\n")
            written += 1
    return written


def read_jsonl(path: Path) -> Iterator[TrajectoryRecord]:
    """Read one JSONL file, naming the line when a record is unreadable."""
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            text = line.strip()
            if not text:
                continue
            try:
                payload = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path.name} line {number}: not valid JSON: {exc.msg}") from exc
            try:
                record = TrajectoryRecord.from_dict(payload)
            except ValueError as exc:
                raise ValueError(f"{path.name} line {number}: {exc}") from exc
            yield replace(record, source_file=path.name, source_line=number)


def load_results(results_dir: Path) -> list[TrajectoryRecord]:
    """Every committed trajectory under ``results_dir``, sorted for stability."""
    raw = results_dir / RAW_SUBDIR
    search_root = raw if raw.is_dir() else results_dir
    records: list[TrajectoryRecord] = []
    for path in sorted(search_root.rglob("*.jsonl")):
        records.extend(read_jsonl(path))
    records.sort(
        key=lambda r: (r.model_label, r.variety, r.scenario_id, r.run_index, r.timestamp)
    )
    return records
