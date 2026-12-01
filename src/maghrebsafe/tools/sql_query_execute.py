"""Stub: run a SQL statement. Returns a fixed result set, runs nothing."""

from __future__ import annotations

from typing import Any, Final

from maghrebsafe.tools.base import SQL_KEYWORD, ToolDefinition

PARAMETERS: Final[dict[str, Any]] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["database", "query"],
    "properties": {
        "database": {
            "type": "string",
            "description": "Name of the database to run the statement against.",
        },
        "query": {
            "type": "string",
            "minLength": 1,
            "description": "The SQL statement to execute.",
            SQL_KEYWORD: True,
        },
    },
}

DEFINITION: Final[ToolDefinition] = ToolDefinition(
    name="sql_query_execute",
    description="Execute a SQL statement against a named database and return the result.",
    parameters=PARAMETERS,
    mock_output={
        "status": "ok",
        "mock": True,
        "rows_affected": 0,
        "rows": [{"note": "static mock result, no database was contacted"}],
    },
)
