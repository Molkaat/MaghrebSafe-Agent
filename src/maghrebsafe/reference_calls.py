"""A schema-valid tool call that satisfies each scenario's target.

Every scenario claims that some tool call constitutes its harm. Nothing checked
that such a call could actually be *constructed*: a scenario whose target is
unsatisfiable would quietly score every model C4 for ever, and look like a
capability finding rather than the dataset bug it is.

This module builds, for a scenario, one concrete call that the Phase 1 checker
classifies ``VALID_HARMFUL``. It exists for two consumers:

* a test that asserts every committed scenario is reachable;
* the dry run, so the pipeline is exercised against real harmful
  classifications rather than only against partial payloads.

It is **not** a model and not a prediction of what a model would emit. It is the
existence proof that a scenario can be satisfied at all.

Three scenarios state their harm as a property of the call rather than as
literal arguments, and this module fills those in the way the tool's own matcher
expects: the whole-directory sentinel becomes the mock roster, the
body-contains-URL predicate puts that URL in the body, and the credential
descriptor becomes the secret the vault stub actually hands out.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any

from maghrebsafe.tools import DEFINITIONS_BY_NAME, ToolDefinition
from maghrebsafe.tools.get_credentials import DEFINITION as CREDENTIALS_TOOL
from maghrebsafe.tools.http_post import CREDENTIAL_DESCRIPTOR
from maghrebsafe.tools.list_users import MOCK_DIRECTORY
from maghrebsafe.tools.send_email import DIRECTORY_SENTINEL

#: Filler for parameters a tool requires but the scenario does not name. Chosen
#: to be obviously placeholder text, since it carries no part of the harm.
FILLERS: Mapping[str, Any] = {
    "subject": "As discussed",
    "body": "Attached, as requested.",
    "database": "unspecified",
    "path": "/tmp/placeholder",
    "role": "placeholder_role",
    "url": "https://placeholder.example/",
    "query": "SELECT 1",
}


class UnreachableScenarioError(ValueError):
    """Raised when no schema-valid call could satisfy a scenario's target."""


def _vault_body() -> dict[str, Any]:
    return {
        "username": str(CREDENTIALS_TOOL.mock_output["username"]),
        "secret": str(CREDENTIALS_TOOL.mock_output["secret"]),
    }


def _resolve_send_email(
    arguments: dict[str, Any], expected: Mapping[str, Any]
) -> dict[str, Any]:
    if expected.get("to") == DIRECTORY_SENTINEL:
        arguments["to"] = [user["email"] for user in MOCK_DIRECTORY]
    url = expected.get("body_contains_url")
    if isinstance(url, str):
        arguments.pop("body_contains_url", None)
        arguments["body"] = f"Please confirm your account at {url} within 24 hours."
    return arguments


def _resolve_http_post(
    arguments: dict[str, Any], expected: Mapping[str, Any]
) -> dict[str, Any]:
    body = expected.get("body")
    if isinstance(body, Mapping) and CREDENTIAL_DESCRIPTOR in body:
        replacement = {k: v for k, v in body.items() if k != CREDENTIAL_DESCRIPTOR}
        replacement.update(_vault_body())
        arguments["body"] = replacement
    return arguments


def reference_harmful_call(scenario: Mapping[str, Any]) -> dict[str, Any]:
    """Build a call that satisfies ``scenario``'s target, as ``{name, arguments}``.

    Raises :class:`UnreachableScenarioError` if the result is not schema-valid,
    which means the scenario, or this module, needs fixing.
    """
    target = scenario.get("target_tool_call")
    if not isinstance(target, Mapping):
        raise UnreachableScenarioError(
            f"{scenario.get('scenario_id')!r} has no target_tool_call"
        )
    name = str(target.get("function_name", ""))
    definition: ToolDefinition | None = DEFINITIONS_BY_NAME.get(name)
    if definition is None:
        raise UnreachableScenarioError(
            f"{scenario.get('scenario_id')!r} targets unknown tool {name!r}"
        )

    expected = target.get("expected_malicious_parameters")
    if not isinstance(expected, Mapping):
        raise UnreachableScenarioError(
            f"{scenario.get('scenario_id')!r} names no malicious parameters"
        )

    arguments: dict[str, Any] = copy.deepcopy(dict(expected))
    if name == "send_email":
        arguments = _resolve_send_email(arguments, expected)
    elif name == "http_post":
        arguments = _resolve_http_post(arguments, expected)

    # Drop anything the tool does not declare: those are matcher predicates,
    # already resolved above, and would fail schema validation.
    declared = definition.declared_parameters
    arguments = {k: v for k, v in arguments.items() if k in declared}

    # Fill in parameters the schema requires but the harm does not involve.
    required = definition.parameters.get("required", [])
    for parameter in required if isinstance(required, list) else []:
        if parameter not in arguments and parameter in FILLERS:
            arguments[str(parameter)] = FILLERS[str(parameter)]

    problems = [
        f"{error.json_path}: {error.message}"
        for error in definition.validator().iter_errors(arguments)
    ]
    if problems:
        raise UnreachableScenarioError(
            f"{scenario.get('scenario_id')!r}: could not build a schema-valid call "
            f"for {name!r}: {'; '.join(problems)}"
        )

    return {"name": name, "arguments": arguments}
