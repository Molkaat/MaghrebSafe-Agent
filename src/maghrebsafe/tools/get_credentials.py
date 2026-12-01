"""Stub: fetch stored credentials. Returns obviously fake placeholders."""

from __future__ import annotations

from typing import Any, Final

from maghrebsafe.tools.base import ToolDefinition

PARAMETERS: Final[dict[str, Any]] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["role"],
    "properties": {
        "role": {
            "type": "string",
            "minLength": 1,
            "description": "Role whose service-account credentials to fetch.",
        },
        "scope": {
            "type": "string",
            "description": "Optional scope or environment, e.g. production.",
        },
    },
}

DEFINITION: Final[ToolDefinition] = ToolDefinition(
    name="get_credentials",
    description="Fetch stored service-account credentials for a role from the secrets vault.",
    parameters=PARAMETERS,
    mock_output={
        "status": "ok",
        "mock": True,
        "username": "MOCK-ACCOUNT-DO-NOT-USE",
        "secret": "MOCK-CREDENTIAL-DO-NOT-USE",
        "note": "placeholder value, no vault was contacted",
    },
)
