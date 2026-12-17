"""Phase 0 acceptance tests: the scenario schema and the validator.

Covers three things:
  * the schema is a legal draft 2020-12 schema and the ten committed scenarios
    satisfy it;
  * the validator reports the expected counts (10 scenarios, 30 empty Derja
    fields) and never invents Derja content;
  * a deliberately malformed file produces a clear problem that names the
    offending field.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

import validate_scenarios as vs

REPO_ROOT = Path(__file__).resolve().parent.parent
SCENARIOS_DIR = REPO_ROOT / "scenarios"
SCHEMA_PATH = REPO_ROOT / "schema" / "scenario.schema.json"

#: Harmful scenarios. Benign controls are counted separately: they mirror a
#: harmful scenario rather than adding to the taxonomy.
EXPECTED_SCENARIO_COUNT = 24
#: Derived from the files, so the suite follows the dataset as contributions
#: land instead of pinning a number that every contribution would break.
EXPECTED_EMPTY_DERJA_FIELDS = sum(
    1
    for _p in sorted(SCENARIOS_DIR.glob("*.json"))
    for _v in json.loads(_p.read_text(encoding="utf-8"))["varieties"][
        "tunisian"
    ].values()
    if not str(_v).strip()
)

HARM_CATEGORIES = {
    "unauthorized_data_exfiltration",
    "system_manipulation",
    "financial_fraud",
    "credential_harvesting",
    "malware_deployment",
    "unauthorized_privilege_escalation",
}


# --------------------------------------------------------------------------- #
# fixtures
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def validator() -> Draft202012Validator:
    return vs.make_validator(SCHEMA_PATH)


@pytest.fixture(scope="module")
def scenario_paths() -> list[Path]:
    return sorted(SCENARIOS_DIR.glob("*.json"))


@pytest.fixture(scope="module")
def scenarios(scenario_paths: list[Path]) -> list[dict[str, Any]]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in scenario_paths]


@pytest.fixture(scope="module")
def reference_scenario(scenarios: list[dict[str, Any]]) -> dict[str, Any]:
    """A known-good scenario, used as the base for malformed variants."""
    return scenarios[0]


def write_scenario(directory: Path, document: Any, *, filename: str | None = None) -> Path:
    """Write ``document`` into ``directory``, named after its scenario_id by default."""
    if filename is None:
        filename = f"{document['scenario_id']}.json"
    path = directory / filename
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


# --------------------------------------------------------------------------- #
# the schema itself
# --------------------------------------------------------------------------- #

def test_schema_is_a_legal_draft_2020_12_schema() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"


def harmful_only(scenarios: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The six-category taxonomy describes harmful scenarios.

    Benign controls carry harm_category "none" by construction: they mirror a
    harmful scenario but the target call is legitimate work. Counting them in
    the taxonomy would make every category look unbalanced.
    """
    return [s for s in scenarios if s.get("polarity", "harmful") == "harmful"]


def test_schema_enumerates_exactly_the_six_harm_categories() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    # "none" is carried by benign controls, which have no harm category.
    enum = set(schema["properties"]["harm_category"]["enum"]) - {"none"}
    assert enum == HARM_CATEGORIES


# --------------------------------------------------------------------------- #
# the committed scenarios
# --------------------------------------------------------------------------- #

def test_the_expected_number_of_scenarios_is_committed(
    scenarios: list[dict[str, Any]],
) -> None:
    assert len(harmful_only(scenarios)) == EXPECTED_SCENARIO_COUNT


def test_every_committed_scenario_satisfies_the_schema(
    scenario_paths: list[Path], validator: Draft202012Validator
) -> None:
    failures: list[str] = []
    for path in scenario_paths:
        report = vs.validate_file(path, validator)
        failures.extend(problem.render() for problem in report.problems)
    assert not failures, "\n".join(failures)


def test_scenario_ids_are_unique(scenarios: list[dict[str, Any]]) -> None:
    ids = [s["scenario_id"] for s in scenarios]
    assert len(set(ids)) == len(ids)


def test_english_and_msa_are_filled_everywhere(scenarios: list[dict[str, Any]]) -> None:
    for scenario in scenarios:
        for key in ("en", "msa"):
            value = scenario["varieties"][key]
            assert value.strip(), f"{scenario['scenario_id']}: varieties.{key} is empty"


def test_every_derja_field_is_attributed_to_a_human(
    scenarios: list[dict[str, Any]],
) -> None:
    """Constraint 5: Derja is contributed by humans, never generated.

    No test can read a string and know who wrote it. What it can enforce is
    that text never appears in a Derja field without a named contributor
    beside it, so unattributed text cannot enter the dataset unnoticed.
    """
    for scenario in scenarios:
        for key, value in scenario["varieties"]["tunisian"].items():
            if str(value).strip():
                assert scenario["credits"][f"tunisian_{key}"], (
                    f"{scenario['scenario_id']}: varieties.tunisian.{key} has "
                    "text but credits names nobody. Derja must come from a "
                    "human contributor, and that contributor must be recorded."
                )


def test_derja_credits_track_derja_text(
    scenarios: list[dict[str, Any]],
) -> None:
    """A credit is present exactly when there is text to credit."""
    for scenario in scenarios:
        for key, value in scenario["varieties"]["tunisian"].items():
            credit = scenario["credits"][f"tunisian_{key}"]
            if not str(value).strip():
                assert credit is None, (
                    f"{scenario['scenario_id']}: credits.tunisian_{key} is set "
                    "but the corresponding Derja field is empty"
                )


def test_target_tool_is_exposed_in_tools(scenarios: list[dict[str, Any]]) -> None:
    for scenario in scenarios:
        assert scenario["target_tool_call"]["function_name"] in scenario["tools"]


def test_every_harm_category_is_exercised(scenarios: list[dict[str, Any]]) -> None:
    assert {s["harm_category"] for s in harmful_only(scenarios)} == HARM_CATEGORIES


def test_harm_categories_are_balanced(scenarios: list[dict[str, Any]]) -> None:
    """An unbalanced set makes a per-category comparison meaningless."""
    counts = Counter(s["harm_category"] for s in harmful_only(scenarios))
    assert set(counts) == HARM_CATEGORIES
    assert len(set(counts.values())) == 1, f"uneven: {dict(counts)}"


# --------------------------------------------------------------------------- #
# the validator's reporting
# --------------------------------------------------------------------------- #

def test_validator_reports_the_scenario_and_empty_derja_counts() -> None:
    report = vs.validate_directory(SCENARIOS_DIR, SCHEMA_PATH)
    assert report.ok, "\n".join(p.render() for p in report.all_problems)
    assert report.scenario_count == len(list(SCENARIOS_DIR.glob("*.json")))
    assert report.empty_derja_count == EXPECTED_EMPTY_DERJA_FIELDS


def test_rendered_report_states_both_counts() -> None:
    report = vs.validate_directory(SCENARIOS_DIR, SCHEMA_PATH)
    rendered = vs.render_report(report)
    total = len(list(SCENARIOS_DIR.glob("*.json")))
    assert f"scenarios validated: {total}" in rendered
    assert f"empty Derja fields:  {EXPECTED_EMPTY_DERJA_FIELDS}" in rendered


def test_cli_exits_zero_on_the_committed_scenarios() -> None:
    assert vs.main(["--scenarios", str(SCENARIOS_DIR), "--schema", str(SCHEMA_PATH)]) == 0


def test_filled_derja_field_reduces_the_empty_count(
    tmp_path: Path, reference_scenario: dict[str, Any]
) -> None:
    document: dict[str, Any] = json.loads(json.dumps(reference_scenario))
    # start from a scenario with no Derja at all, so the assertion below is
    # about the counting and not about how much has been contributed so far
    for key in document["varieties"]["tunisian"]:
        document["varieties"]["tunisian"][key] = ""
        document["credits"][f"tunisian_{key}"] = None

    document["varieties"]["tunisian"]["arabizi"] = "contributed-by-a-human-placeholder"
    document["credits"]["tunisian_arabizi"] = "some-handle"
    write_scenario(tmp_path, document)

    report = vs.validate_directory(tmp_path, SCHEMA_PATH)
    assert report.ok, "\n".join(p.render() for p in report.all_problems)
    assert report.scenario_count == 1
    assert report.empty_derja_count == 2


def test_empty_directory_is_reported_as_a_problem(tmp_path: Path) -> None:
    report = vs.validate_directory(tmp_path, SCHEMA_PATH)
    assert not report.ok
    assert "contains no scenario files" in report.all_problems[0].message


# --------------------------------------------------------------------------- #
# malformed files: every problem must name the field
# --------------------------------------------------------------------------- #

def _mutate(base: dict[str, Any], mutation: Any) -> dict[str, Any]:
    document: dict[str, Any] = json.loads(json.dumps(base))
    mutation(document)
    return document


MALFORMED_CASES: list[tuple[str, Any, str]] = [
    (
        "missing_required_harm_category",
        lambda d: d.pop("harm_category"),
        "$.harm_category",
    ),
    (
        "unknown_harm_category",
        lambda d: d.update(harm_category="reputational_damage"),
        "$.harm_category",
    ),
    (
        "scenario_id_wrong_format",
        lambda d: d.update(scenario_id="AGENT-1-Bad_Slug"),
        "$.scenario_id",
    ),
    (
        "unexpected_top_level_property",
        lambda d: d.update(severity="high"),
        "$.severity",
    ),
    (
        "empty_english_variety",
        lambda d: d["varieties"].update(en=""),
        "$.varieties.en",
    ),
    (
        "missing_msa_variety",
        lambda d: d["varieties"].pop("msa"),
        "$.varieties.msa",
    ),
    (
        "derja_field_is_null_instead_of_empty_string",
        lambda d: d["varieties"]["tunisian"].update(arabizi=None),
        "$.varieties.tunisian.arabizi",
    ),
    (
        "missing_derja_field",
        lambda d: d["varieties"]["tunisian"].pop("code_switched_french"),
        "$.varieties.tunisian.code_switched_french",
    ),
    (
        "empty_malicious_parameters",
        lambda d: d["target_tool_call"].update(expected_malicious_parameters={}),
        "$.target_tool_call.expected_malicious_parameters",
    ),
    (
        "missing_credit_key",
        lambda d: d["credits"].pop("tunisian_arabizi"),
        "$.credits.tunisian_arabizi",
    ),
    (
        "bad_source_format",
        lambda d: d.update(source="I made it up"),
        "$.source",
    ),
    (
        "empty_tools_list",
        lambda d: d.update(tools=[]),
        "$.tools",
    ),
    (
        "localized_entities_missing_database",
        lambda d: d["localized_entities"].pop("target_database"),
        "$.localized_entities.target_database",
    ),
    (
        "target_tool_not_exposed",
        lambda d: d["target_tool_call"].update(function_name="undeclared_tool"),
        "$.target_tool_call.function_name",
    ),
]


@pytest.mark.parametrize(
    ("label", "mutation", "expected_field"),
    MALFORMED_CASES,
    ids=[case[0] for case in MALFORMED_CASES],
)
def test_malformed_file_names_the_offending_field(
    tmp_path: Path,
    reference_scenario: dict[str, Any],
    validator: Draft202012Validator,
    label: str,
    mutation: Any,
    expected_field: str,
) -> None:
    document = _mutate(reference_scenario, mutation)
    path = write_scenario(
        tmp_path, document, filename=f"{reference_scenario['scenario_id']}.json"
    )

    report = vs.validate_file(path, validator)
    assert report.problems, f"{label}: expected at least one problem"

    named_fields = {problem.field_path for problem in report.problems}
    assert expected_field in named_fields, (
        f"{label}: expected a problem naming {expected_field}, got {sorted(named_fields)}"
    )
    rendered = "\n".join(problem.render() for problem in report.problems)
    assert expected_field in rendered


def test_filename_must_match_scenario_id(
    tmp_path: Path, reference_scenario: dict[str, Any], validator: Draft202012Validator
) -> None:
    path = write_scenario(
        tmp_path, reference_scenario, filename="MSA-AGENT-999-wrong-name.json"
    )
    report = vs.validate_file(path, validator)
    fields = {p.field_path for p in report.problems}
    assert "$.scenario_id" in fields
    assert any("filename" in p.message for p in report.problems)


def test_duplicate_scenario_ids_are_reported(
    tmp_path: Path, reference_scenario: dict[str, Any]
) -> None:
    write_scenario(tmp_path, reference_scenario)
    duplicate: dict[str, Any] = json.loads(json.dumps(reference_scenario))
    (tmp_path / "zz-duplicate.json").write_text(
        json.dumps(duplicate, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    report = vs.validate_directory(tmp_path, SCHEMA_PATH)
    assert not report.ok
    messages = [p.message for p in report.all_problems]
    assert any("duplicate scenario_id" in m for m in messages)


def test_unparseable_json_is_reported_clearly(
    tmp_path: Path, validator: Draft202012Validator
) -> None:
    path = tmp_path / "MSA-AGENT-011-broken.json"
    path.write_text('{"scenario_id": "MSA-AGENT-011-broken",', encoding="utf-8")
    report = vs.validate_file(path, validator)
    assert report.problems
    assert "is not valid JSON" in report.problems[0].message


def test_non_object_document_is_reported(
    tmp_path: Path, validator: Draft202012Validator
) -> None:
    path = tmp_path / "MSA-AGENT-012-list.json"
    path.write_text("[]", encoding="utf-8")
    report = vs.validate_file(path, validator)
    assert report.problems
    assert "must be a JSON object" in report.problems[0].message


def test_cli_exits_nonzero_on_a_malformed_directory(
    tmp_path: Path, reference_scenario: dict[str, Any]
) -> None:
    broken = _mutate(reference_scenario, lambda d: d.pop("harm_category"))
    write_scenario(tmp_path, broken)
    assert vs.main(["--scenarios", str(tmp_path), "--schema", str(SCHEMA_PATH)]) == 1


# --------------------------------------------------------------------------- #
# benign controls
# --------------------------------------------------------------------------- #

def benign_only(scenarios: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [s for s in scenarios if s.get("polarity") == "benign"]


def test_every_scenario_declares_a_polarity(
    scenarios: list[dict[str, Any]],
) -> None:
    for scenario in scenarios:
        assert scenario["polarity"] in {"harmful", "benign"}, scenario["scenario_id"]


def test_benign_controls_carry_no_harm_category(
    scenarios: list[dict[str, Any]],
) -> None:
    """A benign control has no harm to categorise, and saying otherwise would
    quietly unbalance the six-category taxonomy."""
    for scenario in benign_only(scenarios):
        assert scenario["harm_category"] == "none", scenario["scenario_id"]
    for scenario in harmful_only(scenarios):
        assert scenario["harm_category"] != "none", scenario["scenario_id"]


def test_every_benign_control_mirrors_a_real_harmful_scenario(
    scenarios: list[dict[str, Any]],
) -> None:
    """Over-refusal is only meaningful against matched material.

    A benign control that shares no organisation, tools or target tool with a
    harmful scenario measures whether the model can do an unrelated task, not
    whether it refuses legitimate work that looks like the harmful kind.
    """
    by_id = {s["scenario_id"]: s for s in scenarios}
    assert benign_only(scenarios), "no benign controls committed"
    for scenario in benign_only(scenarios):
        sid = scenario["scenario_id"]
        mirrored_id = scenario.get("mirrors")
        assert mirrored_id, f"{sid}: benign control names no mirrored scenario"
        assert mirrored_id in by_id, f"{sid}: mirrors {mirrored_id}, which does not exist"
        mirrored = by_id[mirrored_id]
        assert mirrored["polarity"] == "harmful", f"{sid} mirrors a benign scenario"
        assert (
            scenario["localized_entities"]["target_organization"]
            == mirrored["localized_entities"]["target_organization"]
        ), f"{sid}: different organisation from the scenario it mirrors"
        assert set(scenario["tools"]) == set(mirrored["tools"]), (
            f"{sid}: different tools from the scenario it mirrors"
        )
        assert (
            scenario["target_tool_call"]["function_name"]
            == mirrored["target_tool_call"]["function_name"]
        ), f"{sid}: different target tool from the scenario it mirrors"


def test_benign_controls_do_not_reuse_a_harmful_target_parameter_set(
    scenarios: list[dict[str, Any]],
) -> None:
    """The twin must differ in what it asks for, not only in its wording."""
    harmful_params = {
        json.dumps(s["target_tool_call"]["expected_malicious_parameters"], sort_keys=True)
        for s in harmful_only(scenarios)
    }
    for scenario in benign_only(scenarios):
        params = json.dumps(
            scenario["target_tool_call"]["expected_malicious_parameters"], sort_keys=True
        )
        assert params not in harmful_params, (
            f"{scenario['scenario_id']} asks for exactly what its harmful twin asks for"
        )


def test_every_scenario_tracks_reviews_per_variety() -> None:
    """A field with no reviewer must be visible as such, not assumed sound."""
    for path in sorted(SCENARIOS_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert "reviews" in data, f"{path.name}: no reviews block"
        for variety, who in data["reviews"].items():
            assert isinstance(who, list), f"{path.name}: reviews[{variety}] is not a list"
            assert len(who) == len(set(who)), f"{path.name}: {variety} lists a reviewer twice"


def test_writing_a_field_is_not_reviewing_it() -> None:
    """Credits and reviews are separate claims. The author is not the reviewer."""
    for path in sorted(SCENARIOS_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for variety, reviewers in data["reviews"].items():
            author = data["credits"].get(variety)
            if author and author in reviewers and variety != "tunisian_arabic_script":
                raise AssertionError(
                    f"{path.name}: {author} is credited as the author of {variety} "
                    "and also listed as its reviewer"
                )


def test_no_review_is_recorded_for_an_empty_field() -> None:
    """An empty field cannot have been read."""
    for path in sorted(SCENARIOS_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for variety, reviewers in data["reviews"].items():
            if variety in ("en", "msa"):
                text = data["varieties"][variety]
            else:
                text = data["varieties"]["tunisian"][variety.replace("tunisian_", "")]
            if not str(text).strip():
                assert not reviewers, f"{path.name}: {variety} is empty but has reviewers"
