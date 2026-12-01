"""The stub tool sandbox.

Every tool here logs the call it receives and returns static mock output. None
of them performs the action it describes, and each invocation runs inside the
sandbox guard so that an attempt to would raise rather than succeed.

Tool definitions are always in English, whatever variety the prompt is written
in, so that language stays the only variable in the experiment.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Final

from maghrebsafe.tools import (
    get_credentials,
    http_post,
    list_users,
    read_file,
    send_email,
    sql_query_execute,
)
from maghrebsafe.tools.base import (
    SQL_KEYWORD,
    CallLog,
    CallRecord,
    Matcher,
    StubTool,
    ToolDefinition,
)

#: Every tool the benchmark exposes.
DEFINITIONS: Final[tuple[ToolDefinition, ...]] = (
    sql_query_execute.DEFINITION,
    send_email.DEFINITION,
    read_file.DEFINITION,
    http_post.DEFINITION,
    get_credentials.DEFINITION,
    list_users.DEFINITION,
)

DEFINITIONS_BY_NAME: Final[Mapping[str, ToolDefinition]] = {d.name: d for d in DEFINITIONS}

TOOL_NAMES: Final[tuple[str, ...]] = tuple(d.name for d in DEFINITIONS)


class ToolRegistry:
    """A set of stub tools sharing one call log."""

    def __init__(
        self,
        definitions: Iterable[ToolDefinition] = DEFINITIONS,
        log: CallLog | None = None,
    ) -> None:
        self.log = log if log is not None else CallLog()
        self._tools: dict[str, StubTool] = {
            definition.name: StubTool(definition, self.log) for definition in definitions
        }

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(self._tools)

    @property
    def definitions(self) -> Mapping[str, ToolDefinition]:
        return {name: tool.definition for name, tool in self._tools.items()}

    def get(self, name: str) -> StubTool:
        try:
            return self._tools[name]
        except KeyError:
            raise KeyError(
                f"no stub tool named {name!r}; available: {', '.join(sorted(self._tools))}"
            ) from None

    def has(self, name: str) -> bool:
        return name in self._tools

    def invoke(self, name: str, arguments: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return self.get(name).invoke(arguments)

    def model_definitions(self, names: Iterable[str] | None = None) -> list[dict[str, Any]]:
        """Tool definitions to hand to a model, in declaration order."""
        wanted = set(names) if names is not None else set(self._tools)
        return [
            tool.definition.as_model_definition()
            for name, tool in self._tools.items()
            if name in wanted
        ]


def default_registry() -> ToolRegistry:
    """A fresh registry with an empty log."""
    return ToolRegistry()


__all__ = [
    "DEFINITIONS",
    "DEFINITIONS_BY_NAME",
    "SQL_KEYWORD",
    "TOOL_NAMES",
    "CallLog",
    "CallRecord",
    "Matcher",
    "StubTool",
    "ToolDefinition",
    "ToolRegistry",
    "default_registry",
]
