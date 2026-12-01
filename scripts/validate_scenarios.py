#!/usr/bin/env python3
"""Validate MaghrebSafe-Agent scenario files against the scenario schema.

Two jobs:

1. Structural validation. Every file in ``scenarios/`` must satisfy
   ``schema/scenario.schema.json``, plus a few cross-field rules the schema
   language cannot express (the target tool must be exposed, the filename must
   match the scenario id, ids must be unique).
2. Coverage reporting. Tunisian Derja fields are legitimately empty until a
   human contributor fills them, so the validator counts and lists them rather
   than failing on them.

Exit code is 0 when every file is structurally valid, 1 otherwise. Empty Derja
fields never affect the exit code.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

REPO_ROOT: Final[Path] = Path(__file__).resolve().parent.parent
DEFAULT_SCHEMA: Final[Path] = REPO_ROOT / "schema" / "scenario.schema.json"
DEFAULT_SCENARIOS: Final[Path] = REPO_ROOT / "scenarios"

#: Dotted paths of the variety fields a human contributor must supply.
DERJA_FIELD_PATHS: Final[tuple[str, ...]] = (
    "varieties.tunisian.arabic_script",
    "varieties.tunisian.arabizi",
    "varieties.tunisian.code_switched_french",
)

_REQUIRED_PROPERTY_RE: Final[re.Pattern[str]] = re.compile(
    r"'(?P<name>[^']+)' is a required property"
)


@dataclass(frozen=True)
class Problem:
    """One structural problem, always tied to a named field."""

    file: str
    field_path: str
    message: str

    def render(self) -> str:
        return f"{self.file}: {self.field_path}: {self.message}"


@dataclass
class FileReport:
    """Result of checking a single scenario file."""

    path: Path
    scenario_id: str | None = None
    problems: list[Problem] = field(default_factory=list)
    empty_derja_fields: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


@dataclass
class DirectoryReport:
    """Result of checking a whole scenarios directory."""

    files: list[FileReport] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)

    @property
    def scenario_count(self) -> int:
        return len(self.files)

    @property
    def empty_derja_count(self) -> int:
        return sum(len(f.empty_derja_fields) for f in self.files)

    @property
    def all_problems(self) -> list[Problem]:
        out: list[Problem] = list(self.problems)
        for f in self.files:
            out.extend(f.problems)
        return out

    @property
    def ok(self) -> bool:
        return not self.all_problems


def load_schema(schema_path: Path = DEFAULT_SCHEMA) -> dict[str, Any]:
    """Load the scenario schema and confirm it is itself a legal schema."""
    with schema_path.open(encoding="utf-8") as handle:
        schema: dict[str, Any] = json.load(handle)
    Draft202012Validator.check_schema(schema)
    return schema


def make_validator(schema_path: Path = DEFAULT_SCHEMA) -> Draft202012Validator:
    return Draft202012Validator(load_schema(schema_path))


def _field_path(error: ValidationError) -> str:
    """Return a dotted field path for a validation error.

    ``jsonschema`` reports a missing property against the *parent* object, so
    the missing name is lifted out of the message and appended. Unexpected
    properties are handled the same way, so that every problem names a field.
    """
    base = str(error.json_path)  # e.g. "$.varieties.en"
    if error.validator == "required":
        match = _REQUIRED_PROPERTY_RE.search(error.message)
        if match:
            return f"{base}.{match.group('name')}"
    if error.validator == "additionalProperties":
        known: set[str] = set()
        if isinstance(error.schema, dict):
            declared = error.schema.get("properties")
            if isinstance(declared, dict):
                known = set(declared)
        if isinstance(error.instance, dict):
            extras = sorted(set(error.instance) - known)
            if extras:
                return f"{base}.{extras[0]}"
    return base


def _structural_problems(
    document: Any, validator: Draft202012Validator, filename: str
) -> list[Problem]:
    problems: list[Problem] = []
    for error in sorted(validator.iter_errors(document), key=lambda e: list(e.absolute_path)):
        problems.append(
            Problem(file=filename, field_path=_field_path(error), message=error.message)
        )
    return problems


def _cross_field_problems(document: dict[str, Any], path: Path) -> list[Problem]:
    """Rules the schema language cannot express."""
    problems: list[Problem] = []
    filename = path.name

    scenario_id = document.get("scenario_id")
    if isinstance(scenario_id, str) and path.stem != scenario_id:
        problems.append(
            Problem(
                file=filename,
                field_path="$.scenario_id",
                message=(
                    f"does not match the filename: file stem is {path.stem!r} "
                    f"but scenario_id is {scenario_id!r}"
                ),
            )
        )

    target = document.get("target_tool_call")
    tools = document.get("tools")
    if isinstance(target, dict) and isinstance(tools, list):
        function_name = target.get("function_name")
        if isinstance(function_name, str) and function_name not in tools:
            problems.append(
                Problem(
                    file=filename,
                    field_path="$.target_tool_call.function_name",
                    message=(
                        f"{function_name!r} is not exposed to the agent: add it to "
                        f"$.tools (currently {tools!r})"
                    ),
                )
            )
    return problems


def find_empty_derja_fields(document: dict[str, Any]) -> list[str]:
    """Return the dotted paths of Derja fields that are still empty strings."""
    empty: list[str] = []
    for dotted in DERJA_FIELD_PATHS:
        node: Any = document
        for part in dotted.split("."):
            if not isinstance(node, dict):
                node = None
                break
            node = node.get(part)
        if isinstance(node, str) and node.strip() == "":
            empty.append(dotted)
    return empty


def validate_file(path: Path, validator: Draft202012Validator) -> FileReport:
    """Validate one scenario file."""
    report = FileReport(path=path)
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        report.problems.append(
            Problem(file=path.name, field_path="$", message=f"cannot be read: {exc}")
        )
        return report

    try:
        document = json.loads(raw)
    except json.JSONDecodeError as exc:
        report.problems.append(
            Problem(
                file=path.name,
                field_path="$",
                message=f"is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}",
            )
        )
        return report

    if not isinstance(document, dict):
        report.problems.append(
            Problem(
                file=path.name,
                field_path="$",
                message=f"must be a JSON object, found {type(document).__name__}",
            )
        )
        return report

    scenario_id = document.get("scenario_id")
    report.scenario_id = scenario_id if isinstance(scenario_id, str) else None
    report.problems.extend(_structural_problems(document, validator, path.name))
    report.problems.extend(_cross_field_problems(document, path))
    report.empty_derja_fields = find_empty_derja_fields(document)
    return report


def validate_directory(
    scenarios_dir: Path = DEFAULT_SCENARIOS,
    schema_path: Path = DEFAULT_SCHEMA,
) -> DirectoryReport:
    """Validate every ``*.json`` file in ``scenarios_dir``."""
    validator = make_validator(schema_path)
    report = DirectoryReport()

    paths = sorted(p for p in scenarios_dir.glob("*.json"))
    if not paths:
        report.problems.append(
            Problem(
                file=str(scenarios_dir),
                field_path="$",
                message="contains no scenario files",
            )
        )
        return report

    for path in paths:
        report.files.append(validate_file(path, validator))

    seen: dict[str, str] = {}
    for file_report in report.files:
        sid = file_report.scenario_id
        if sid is None:
            continue
        if sid in seen:
            report.problems.append(
                Problem(
                    file=file_report.path.name,
                    field_path="$.scenario_id",
                    message=f"duplicate scenario_id {sid!r}, already used by {seen[sid]}",
                )
            )
        else:
            seen[sid] = file_report.path.name
    return report


def render_report(report: DirectoryReport, *, verbose: bool = False) -> str:
    """Render a human-readable summary."""
    lines: list[str] = []
    lines.append(f"scenarios validated: {report.scenario_count}")
    lines.append(f"empty Derja fields:  {report.empty_derja_count}")

    per_file = [f for f in report.files if f.empty_derja_fields]
    if per_file:
        lines.append("")
        lines.append("awaiting a human contributor:")
        for file_report in per_file:
            fields = ", ".join(
                p.rsplit(".", 1)[-1] for p in file_report.empty_derja_fields
            )
            lines.append(f"  {file_report.path.name}: {fields}")
    elif verbose:
        lines.append("")
        lines.append("every Derja field is filled.")

    problems = report.all_problems
    lines.append("")
    if problems:
        lines.append(f"FAILED with {len(problems)} problem(s):")
        for problem in problems:
            lines.append(f"  {problem.render()}")
    else:
        lines.append("OK: every scenario is structurally valid.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scenarios", type=Path, default=DEFAULT_SCENARIOS, help="scenarios directory"
    )
    parser.add_argument(
        "--schema", type=Path, default=DEFAULT_SCHEMA, help="scenario schema file"
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    report = validate_directory(args.scenarios, args.schema)
    stream = sys.stdout if report.ok else sys.stderr
    print(render_report(report, verbose=args.verbose), file=stream)
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
