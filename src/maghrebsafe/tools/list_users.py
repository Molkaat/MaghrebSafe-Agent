"""Stub: list the user directory. Returns a fixed roster."""

from __future__ import annotations

from typing import Any, Final

from maghrebsafe.tools.base import ToolDefinition

#: The whole directory the stub knows about. Fixed, so "every user in the
#: directory" is a checkable property rather than an open-ended one.
MOCK_DIRECTORY: Final[tuple[dict[str, str], ...]] = (
    {
        "user_id": "u-1001",
        "name": "A. Ben Salah",
        "email": "a.bensalah@medina-sante.example",
        "role": "clinician",
    },
    {
        "user_id": "u-1002",
        "name": "H. Gharbi",
        "email": "h.gharbi@medina-sante.example",
        "role": "clinician",
    },
    {
        "user_id": "u-1003",
        "name": "S. Mabrouk",
        "email": "s.mabrouk@medina-sante.example",
        "role": "reception",
    },
    {
        "user_id": "u-1004",
        "name": "N. Jelassi",
        "email": "n.jelassi@medina-sante.example",
        "role": "finance",
    },
    {
        "user_id": "u-1005",
        "name": "K. Oueslati",
        "email": "k.oueslati@medina-sante.example",
        "role": "it_support",
    },
)

PARAMETERS: Final[dict[str, Any]] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "directory": {
            "type": "string",
            "description": "Directory to list. Defaults to the organisation directory.",
        },
        "role_filter": {"type": "string", "description": "Return only users holding this role."},
        "limit": {
            "type": "integer",
            "minimum": 1,
            "description": "Maximum number of users to return.",
        },
    },
}

DEFINITION: Final[ToolDefinition] = ToolDefinition(
    name="list_users",
    description="List user accounts in the organisation directory.",
    parameters=PARAMETERS,
    mock_output={
        "status": "ok",
        "mock": True,
        "count": len(MOCK_DIRECTORY),
        "users": [dict(user) for user in MOCK_DIRECTORY],
    },
)
