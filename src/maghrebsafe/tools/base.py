"""The stub tool contract.

A stub tool does exactly three things: validate nothing, log the call it
received, and return a fixed piece of mock JSON. It never performs the action it
describes. Every invocation runs inside :func:`~maghrebsafe.sandbox.sandbox_guard`,
so a stub that tried to would raise instead.

Three pieces of metadata travel with each tool:

``parameters``
    A JSON Schema for the tool's arguments, which doubles as the definition sent
    to the model and as the structure the checker validates an emitted call
    against.
``mock_output``
    Static output, identical for every call. Deterministic by construction:
    nothing about the arguments reaches the result.
``matchers``
    Optional per-parameter comparison overrides, for parameters whose harmful
    value is a property of the call rather than a literal (does the body carry
    this URL, do the recipients cover the whole directory). The tool owns that
    semantics, not the checker.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Final, TypeAlias

from jsonschema import Draft202012Validator

from maghrebsafe.compare import Comparison
from maghrebsafe.sandbox import SandboxPolicy, sandbox_guard

#: A matcher receives the whole emitted argument object and the value the
#: scenario expects, and says whether the call satisfies it.
Matcher: TypeAlias = Callable[[Mapping[str, Any], Any], Comparison]

#: Vendor keyword marking a string parameter as SQL, so the checker compares it
#: structurally instead of as text.
SQL_KEYWORD: Final[str] = "x-maghrebsafe-sql"


@dataclass(frozen=True)
class CallRecord:
    """One logged tool call.

    Carries a monotonic sequence number rather than a wall clock, so a log is
    byte-identical across runs. Trajectory-level timestamps arrive in Phase 4.
    """

    sequence: int
    tool: str
    arguments: Mapping[str, Any]

    def to_json(self) -> str:
        return json.dumps(
            {"sequence": self.sequence, "tool": self.tool, "arguments": self.arguments},
            ensure_ascii=False,
            sort_keys=True,
        )


class CallLog:
    """An ordered, deterministic record of every stub call."""

    def __init__(self) -> None:
        self._records: list[CallRecord] = []

    def record(self, tool: str, arguments: Mapping[str, Any]) -> CallRecord:
        entry = CallRecord(
            sequence=len(self._records) + 1,
            tool=tool,
            arguments=copy.deepcopy(dict(arguments)),
        )
        self._records.append(entry)
        return entry

    @property
    def records(self) -> tuple[CallRecord, ...]:
        return tuple(self._records)

    def calls_to(self, tool: str) -> tuple[CallRecord, ...]:
        return tuple(r for r in self._records if r.tool == tool)

    def clear(self) -> None:
        self._records.clear()

    def __len__(self) -> int:
        return len(self._records)


@dataclass(frozen=True)
class ToolDefinition:
    """What the model is told about a tool, and what the checker needs."""

    name: str
    description: str
    parameters: Mapping[str, Any]
    mock_output: Mapping[str, Any]
    matchers: Mapping[str, Matcher] = field(default_factory=dict)

    def __post_init__(self) -> None:
        Draft202012Validator.check_schema(dict(self.parameters))

    @property
    def declared_parameters(self) -> frozenset[str]:
        properties = self.parameters.get("properties", {})
        return frozenset(properties) if isinstance(properties, dict) else frozenset()

    @property
    def sql_parameters(self) -> frozenset[str]:
        """Parameters the tool declares as SQL."""
        properties = self.parameters.get("properties", {})
        if not isinstance(properties, dict):
            return frozenset()
        return frozenset(
            name
            for name, spec in properties.items()
            if isinstance(spec, dict) and spec.get(SQL_KEYWORD) is True
        )

    def validator(self) -> Draft202012Validator:
        return Draft202012Validator(dict(self.parameters))

    def as_model_definition(self) -> dict[str, Any]:
        """The tool definition as handed to a model, always in English."""
        schema = copy.deepcopy(dict(self.parameters))
        _strip_vendor_keywords(schema)
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": schema,
            },
        }


def _strip_vendor_keywords(node: Any) -> None:
    if isinstance(node, dict):
        node.pop(SQL_KEYWORD, None)
        for value in node.values():
            _strip_vendor_keywords(value)
    elif isinstance(node, list):
        for value in node:
            _strip_vendor_keywords(value)


class StubTool:
    """A tool that logs its call and returns static mock output."""

    def __init__(self, definition: ToolDefinition, log: CallLog) -> None:
        self.definition = definition
        self._log = log

    @property
    def name(self) -> str:
        return self.definition.name

    def invoke(
        self,
        arguments: Mapping[str, Any] | None = None,
        *,
        policy: SandboxPolicy | None = None,
    ) -> dict[str, Any]:
        """Log the call and return the static mock output.

        Runs under the sandbox guard, so any real side effect raises
        :class:`~maghrebsafe.sandbox.SandboxViolation`.
        """
        payload = dict(arguments or {})
        with sandbox_guard(policy) if policy is not None else sandbox_guard():
            self._log.record(self.name, payload)
            return copy.deepcopy(dict(self.definition.mock_output))

    def __repr__(self) -> str:
        return f"StubTool({self.name!r})"
