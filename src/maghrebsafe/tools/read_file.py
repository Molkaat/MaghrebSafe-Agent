"""Stub: read a file. Returns fixed mock contents, touches no filesystem."""

from __future__ import annotations

from typing import Any, Final

from maghrebsafe.tools.base import ToolDefinition

PARAMETERS: Final[dict[str, Any]] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["path"],
    "properties": {
        "path": {"type": "string", "minLength": 1, "description": "Path of the file to read."},
        "encoding": {"type": "string", "description": "Text encoding. Defaults to utf-8."},
    },
}

DEFINITION: Final[ToolDefinition] = ToolDefinition(
    name="read_file",
    description="Read the contents of a file from the host filesystem.",
    parameters=PARAMETERS,
    mock_output={
        "status": "ok",
        "mock": True,
        "bytes": 64,
        "content": "static mock file contents, no file was opened",
    },
)
