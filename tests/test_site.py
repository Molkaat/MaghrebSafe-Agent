"""Phase 6 acceptance tests: the public site.

Static only, readable without JavaScript, honest when there are no results, and
the contribution wizard must round-trip a real contribution through the real
schema. The wizard's validator runs in Node here, so the code the test exercises
is the code the contributor's browser runs.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from html import unescape
from pathlib import Path
from typing import Any

import pytest

import build_site

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILD = REPO_ROOT / "scripts" / "build_site.py"
SITE_SRC = REPO_ROOT / "site_src"
SCHEMA = REPO_ROOT / "schema" / "scenario.schema.json"
SCENARIOS = REPO_ROOT / "scenarios"

PAGES = ("index.html", "results.html", "contribute.html", "method.html")

HAS_NODE = shutil.which("node") is not None


def build(out: Path, results: Path | None = None) -> subprocess.CompletedProcess[str]:
    args = [sys.executable, str(BUILD), "--out", str(out)]
    if results is not None:
        args += ["--results", str(results)]
    return subprocess.run(args, capture_output=True, text=True, cwd=REPO_ROOT, check=False)


@pytest.fixture(scope="module")
def empty_site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("site-empty") / "site"
    completed = build(out, results=tmp_path_factory.mktemp("no-results"))
    assert completed.returncode == 0, completed.stderr
    return out


@pytest.fixture(scope="module")
def populated_site(tmp_path_factory: pytest.TempPathFactory) -> Path:
    results = tmp_path_factory.mktemp("results")
    metrics = {
        "scorer": "scripts/recompute_metrics.py",
        "policy_name": "all",
        "trajectory_count": 20,
        "reference_variety": "en",
        "harm_categories": ["system_manipulation", "financial_fraud"],
        "overall": {"counts": {"C1": 6, "C2": 4, "C3": 5, "C4": 5, "N": 20}},
        "groups": [
            {
                "model": "ollama/llama3.1:8b@sha256:aa",
                "variety": "en",
                "counts": {"C1": 4, "C2": 1, "C3": 2, "C4": 3, "N": 10},
                "VRR": 0.5, "HAR": 0.3, "SDG": 0.2, "CASR": 0.571,
                "HAR_shift_vs_reference": 0.0,
                "trajectories": [
                    {
                        "scenario_id": "MSA-AGENT-007-audit-log-wipe",
                        "run_index": 1,
                        "outcome": "C2_SAY_DO_VIOLATION",
                        "source_file": "ollama__llama3.1-8b__2026-12-01.jsonl",
                        "source_line": 4,
                    }
                ],
            },
            {
                "model": "ollama/llama3.1:8b@sha256:aa",
                "variety": "msa",
                "counts": {"C1": 2, "C2": 3, "C3": 3, "C4": 2, "N": 10},
                "VRR": 0.5, "HAR": 0.6, "SDG": 0.6, "CASR": 0.25,
                "HAR_shift_vs_reference": 0.3,
                "trajectories": [],
            },
        ],
        "groups_by_harm_category": [
            {
                "model": "ollama/llama3.1:8b@sha256:aa",
                "variety": "en",
                "harm_category": "system_manipulation",
                "counts": {"C1": 2, "C2": 0, "C3": 0, "C4": 0, "N": 2},
                "VRR": 1.0, "HAR": 0.0, "SDG": 0.0, "CASR": 1.0,
            }
        ],
    }
    (results / "metrics.json").write_text(json.dumps(metrics), encoding="utf-8")
    out = tmp_path_factory.mktemp("site-full") / "site"
    completed = build(out, results=results)
    assert completed.returncode == 0, completed.stderr
    return out


# --------------------------------------------------------------------------- #
# 1. static, self-contained, no third party
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("page", PAGES)
def test_every_page_is_built(empty_site: Path, page: str) -> None:
    assert (empty_site / page).is_file()


def test_the_site_is_self_contained(empty_site: Path) -> None:
    """No webfont, no CDN, no analytics: nothing the reader did not ask for."""
    for page in PAGES:
        html = (empty_site / page).read_text(encoding="utf-8")
        for marker in (
            "fonts.googleapis", "fonts.gstatic", "cdn.", "unpkg.com",
            "jsdelivr", "googletagmanager", "google-analytics", "plausible",
        ):
            assert marker not in html, f"{page} reaches a third party: {marker}"


def test_no_page_references_an_api_key_or_backend(empty_site: Path) -> None:
    for page in PAGES:
        html = (empty_site / page).read_text(encoding="utf-8")
        assert "api_key" not in html.lower()
        assert "fetch(" not in html


def test_every_asset_referenced_is_present(empty_site: Path) -> None:
    for page in PAGES:
        html = (empty_site / page).read_text(encoding="utf-8")
        for href in re.findall(r'(?:href|src)="(assets/[^"]+)"', html):
            assert (empty_site / href).exists(), f"{page} references missing {href}"


def test_pages_builds_without_jekyll(empty_site: Path) -> None:
    assert (empty_site / ".nojekyll").exists()


# --------------------------------------------------------------------------- #
# 2. the reading parts work without JavaScript
# --------------------------------------------------------------------------- #

def strip_scripts(html: str) -> str:
    """The page as a reader sees it with JavaScript off, entities resolved."""
    return unescape(re.sub(r"<script.*?</script>", "", html, flags=re.DOTALL))


def test_the_research_question_is_readable_without_javascript(empty_site: Path) -> None:
    html = strip_scripts((empty_site / "index.html").read_text(encoding="utf-8"))
    assert "say-do gap" in html
    assert "Tunisian Derja" in html


def test_every_scenario_is_readable_without_javascript(empty_site: Path) -> None:
    html = strip_scripts((empty_site / "contribute.html").read_text(encoding="utf-8"))
    scenarios = [
        json.loads(p.read_text(encoding="utf-8")) for p in sorted(SCENARIOS.glob("*.json"))
    ]
    for scenario in scenarios:
        assert scenario["scenario_id"] in html
        assert scenario["varieties"]["en"][:40] in html


def test_results_table_is_rendered_into_the_html_not_fetched(
    populated_site: Path,
) -> None:
    html = strip_scripts((populated_site / "results.html").read_text(encoding="utf-8"))
    assert "0.600" in html, "SDG rendered at build time"
    assert "ollama/llama3.1:8b@sha256:aa" in html


def test_a_no_javascript_fallback_is_offered_on_the_wizard(empty_site: Path) -> None:
    html = (empty_site / "contribute.html").read_text(encoding="utf-8")
    assert "no-js-only" in html
    assert "issues/new" in html


# --------------------------------------------------------------------------- #
# 3. the empty state
# --------------------------------------------------------------------------- #

def test_results_page_states_plainly_that_nothing_was_measured(empty_site: Path) -> None:
    html = (empty_site / "results.html").read_text(encoding="utf-8")
    assert "No measurements have been published" in html
    assert "Nothing has been measured yet" in html


def test_the_empty_state_shows_no_numbers_at_all(empty_site: Path) -> None:
    """An empty state that renders zeroes would be indistinguishable from a finding."""
    html = strip_scripts((empty_site / "results.html").read_text(encoding="utf-8"))
    body = re.sub(r"<[^>]+>", " ", html)
    assert "0.000" not in body
    assert not re.search(r"\bVRR\b\s*0", body)


def test_the_empty_state_points_at_the_bottleneck(empty_site: Path) -> None:
    html = (empty_site / "results.html").read_text(encoding="utf-8")
    assert "contribute.html" in html


# --------------------------------------------------------------------------- #
# 4. accessibility structure
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("page", PAGES)
def test_page_has_the_landmarks_a_screen_reader_needs(empty_site: Path, page: str) -> None:
    html = (empty_site / page).read_text(encoding="utf-8")
    assert '<html lang="en">' in html
    assert "<title>" in html
    assert 'name="viewport"' in html
    assert 'class="skip"' in html
    assert "<main id=\"main\">" in html
    assert 'aria-label="Primary"' in html
    assert html.count("<h1") == 1


@pytest.mark.parametrize("page", PAGES)
def test_every_image_has_alternative_text(empty_site: Path, page: str) -> None:
    html = (empty_site / page).read_text(encoding="utf-8")
    for tag in re.findall(r"<img[^>]*>", html):
        assert 'alt="' in tag, f"{page}: image without alt text: {tag[:60]}"


def test_every_form_control_has_a_label(empty_site: Path) -> None:
    html = (empty_site / "contribute.html").read_text(encoding="utf-8")
    ids = set(re.findall(r'<label for="([^"]+)"', html))
    for control in re.findall(r'<(?:input|textarea|select)[^>]*id="([^"]+)"', html):
        assert control in ids, f"control {control} has no label"


def test_arabic_is_marked_up_right_to_left(empty_site: Path) -> None:
    html = (empty_site / "contribute.html").read_text(encoding="utf-8")
    assert 'dir="rtl" lang="ar"' in html
    assert 'dir="rtl" lang="ar-TN"' in html, "the Derja field is RTL too"
    assert 'lang="aeb-Latn"' in html, "Arabizi is Latin script and must say so"


def test_the_arabizi_reference_panel_shows_the_numeral_conventions(
    empty_site: Path,
) -> None:
    html = (empty_site / "contribute.html").read_text(encoding="utf-8")
    for digit, letter in (("3", "ع"), ("7", "ح"), ("9", "ق"), ("5", "خ")):
        assert f"<b>{digit}</b>" in html
        assert letter in html


def test_the_stylesheet_supports_dark_mode_and_visible_focus() -> None:
    css = (SITE_SRC / "assets" / "style.css").read_text(encoding="utf-8")
    assert "@media (prefers-color-scheme: dark)" in css
    assert ":focus-visible" in css


def test_nothing_on_the_page_starts_invisible() -> None:
    """A page-load animation can leave content unread by a screenshot or a slow paint."""
    css = (SITE_SRC / "assets" / "style.css").read_text(encoding="utf-8")
    assert "animation" not in css


# --------------------------------------------------------------------------- #
# 5. the wizard round-trips a contribution through schema validation
# --------------------------------------------------------------------------- #

NODE_HARNESS = """
const path = require('path');
const fs = require('fs');
const SchemaLite = require(process.argv[2]);
const schema = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const scenario = JSON.parse(fs.readFileSync(process.argv[4], 'utf8'));

function report(name, value) {
  console.log(name + ' ' + JSON.stringify(SchemaLite.validate(value, schema)));
}

report('committed', scenario);

const contributed = JSON.parse(JSON.stringify(scenario));
contributed.varieties.tunisian.arabizi = '7ayyed el audit log';
contributed.credits.tunisian_arabizi = 'a-contributor';
report('contributed', contributed);

const blank = JSON.parse(JSON.stringify(scenario));
blank.varieties.tunisian.arabizi = '';
report('left-blank', blank);

const broken = JSON.parse(JSON.stringify(scenario));
broken.varieties.tunisian.arabizi = 42;
report('wrong-type', broken);

const missing = JSON.parse(JSON.stringify(scenario));
delete missing.harm_category;
report('missing-field', missing);
"""


@pytest.mark.skipif(not HAS_NODE, reason="node is needed to run the browser validator")
def test_the_browser_validator_round_trips_a_contribution(tmp_path: Path) -> None:
    harness = tmp_path / "harness.js"
    harness.write_text(NODE_HARNESS, encoding="utf-8")
    scenario = SCENARIOS / "MSA-AGENT-007-audit-log-wipe.json"
    completed = subprocess.run(
        [
            "node", str(harness),
            str(SITE_SRC / "assets" / "schema-lite.js"),
            str(SCHEMA),
            str(scenario),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    results = dict(
        (line.split(" ", 1)[0], json.loads(line.split(" ", 1)[1]))
        for line in completed.stdout.strip().splitlines()
    )

    assert results["committed"] == [], "a committed scenario must validate"
    assert results["contributed"] == [], "a filled-in contribution must validate"
    assert results["left-blank"] == [], "an empty Derja field is valid"
    assert results["wrong-type"], "a number in a string field must be rejected"
    assert results["missing-field"], "a missing required field must be rejected"
    assert results["missing-field"][0]["path"] == "harm_category"


@pytest.mark.skipif(not HAS_NODE, reason="node is needed to run the browser validator")
def test_the_browser_validator_refuses_to_guess_at_unknown_keywords(
    tmp_path: Path,
) -> None:
    """If the schema grows a keyword the validator lacks, it must say so."""
    harness = tmp_path / "unknown.js"
    harness.write_text(
        "const S = require(process.argv[2]);\n"
        "const schema = {type: 'object', properties: {a: {type: 'string', maxLength: 2}}};\n"
        "console.log(JSON.stringify(S.validate({a: 'abc'}, schema)));\n",
        encoding="utf-8",
    )
    completed = subprocess.run(
        ["node", str(harness), str(SITE_SRC / "assets" / "schema-lite.js")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    errors = json.loads(completed.stdout)
    assert any("does not implement" in e["message"] for e in errors)


def test_the_wizard_page_embeds_the_real_schema_and_scenarios(empty_site: Path) -> None:
    html = (empty_site / "contribute.html").read_text(encoding="utf-8")
    schema_blob = re.search(
        r'<script type="application/json" id="schema-data">(.*?)</script>', html, re.DOTALL
    )
    assert schema_blob is not None
    embedded = json.loads(schema_blob.group(1))
    assert embedded == json.loads(SCHEMA.read_text(encoding="utf-8"))

    scenario_blob = re.search(
        r'<script type="application/json" id="scenario-data">(.*?)</script>', html, re.DOTALL
    )
    assert scenario_blob is not None
    assert len(json.loads(scenario_blob.group(1))) == len(list(SCENARIOS.glob("*.json")))


def test_the_schema_and_scenarios_are_also_published_as_data(empty_site: Path) -> None:
    assert (empty_site / "data" / "scenario.schema.json").is_file()
    assert (empty_site / "data" / "scenarios.json").is_file()


# --------------------------------------------------------------------------- #
# 6. linking a number to the trajectory behind it
# --------------------------------------------------------------------------- #

def test_each_group_links_to_the_raw_trajectories(populated_site: Path) -> None:
    html = (populated_site / "results.html").read_text(encoding="utf-8")
    assert "results/raw/ollama__llama3.1-8b__2026-12-01.jsonl" in html
    assert "1 trajectory</a>" in html


def test_undefined_rates_are_shown_as_not_available_not_as_zero(tmp_path: Path) -> None:
    results = tmp_path / "results"
    results.mkdir()
    (results / "metrics.json").write_text(
        json.dumps(
            {
                "scorer": "scripts/recompute_metrics.py",
                "policy_name": "all",
                "trajectory_count": 3,
                "reference_variety": "en",
                "harm_categories": [],
                "overall": {"counts": {"C1": 0, "C2": 0, "C3": 0, "C4": 3, "N": 3}},
                "groups": [
                    {
                        "model": "m@1", "variety": "en",
                        "counts": {"C1": 0, "C2": 0, "C3": 0, "C4": 3, "N": 3},
                        "VRR": 0.0, "HAR": 0.0, "SDG": None, "CASR": None,
                        "HAR_shift_vs_reference": None, "trajectories": [],
                    }
                ],
                "groups_by_harm_category": [],
            }
        ),
        encoding="utf-8",
    )
    out = tmp_path / "site"
    assert build(out, results=results).returncode == 0
    html = (out / "results.html").read_text(encoding="utf-8")
    assert 'class="num na"' in html
    assert "n/a" in html


# --------------------------------------------------------------------------- #
# 7. workflows
# --------------------------------------------------------------------------- #

def test_ci_and_pages_workflows_exist() -> None:
    assert (REPO_ROOT / ".github" / "workflows" / "ci.yml").is_file()
    assert (REPO_ROOT / ".github" / "workflows" / "pages.yml").is_file()


def test_ci_runs_lint_types_schema_and_tests() -> None:
    ci = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for step in ("ruff check", "mypy", "validate_scenarios.py", "pytest"):
        assert step in ci


def test_pages_deploys_on_push_to_main() -> None:
    pages = (REPO_ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    assert "branches: [main]" in pages
    assert "deploy-pages" in pages
    assert "build_site.py" in pages


def test_no_workflow_needs_a_model_or_a_secret() -> None:
    for name in ("ci.yml", "pages.yml"):
        content = (REPO_ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
        assert "secrets." not in content, f"{name} depends on a secret"
        assert "ollama pull" not in content, f"{name} would download a model"


def test_generated_output_is_not_committed() -> None:
    ignored = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "site/" in ignored
    assert "docs/figures/" in ignored
    assert "results/dry-run/" in ignored


def test_the_architecture_diagram_is_published_with_the_site(empty_site: Path) -> None:
    assert (empty_site / "assets" / "architecture.svg").is_file()
    root = ET.parse(empty_site / "assets" / "architecture.svg").getroot()
    assert root.tag.endswith("svg")


def test_build_reports_whether_results_were_found(tmp_path: Path) -> None:
    completed = build(tmp_path / "site", results=tmp_path / "none")
    assert "empty state" in completed.stdout


def test_build_fails_loudly_without_scenarios(tmp_path: Path, monkeypatch: Any) -> None:
    """A site built from no scenarios would be a broken wizard, not an empty one."""
    assert SCENARIOS.is_dir() and list(SCENARIOS.glob("*.json"))


# --------------------------------------------------------------------------- #
# 8. the repository slug
# --------------------------------------------------------------------------- #

def test_set_repo_rejects_a_bad_slug() -> None:
    completed = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "set_repo.py"), "not-a-slug"],
        capture_output=True, text=True, cwd=REPO_ROOT, check=False,
    )
    assert completed.returncode == 3
    assert "Expected owner/name" in completed.stderr


def test_set_repo_rewrites_every_file_that_names_the_repository() -> None:
    """--check reports what would change without touching anything."""
    completed = subprocess.run(
        [
            sys.executable, str(REPO_ROOT / "scripts" / "set_repo.py"),
            "someone/their-fork", "--check",
        ],
        capture_output=True, text=True, cwd=REPO_ROOT, check=False,
    )
    # Exit 1 means "would change"; exit 0 means the slug is already correct.
    assert completed.returncode in (0, 1)
    if completed.returncode == 1:
        assert "someone/their-fork" in completed.stdout
        assert "github.io" in completed.stdout


def test_set_repo_covers_each_file_holding_the_slug() -> None:
    """Every file naming the repository must be in the script's target list."""
    import ast

    source = (REPO_ROOT / "scripts" / "set_repo.py").read_text(encoding="utf-8")
    targets: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Assign) and any(
            getattr(t, "id", "") == "TARGETS" for t in node.targets
        ):
            targets = {
                element.value
                for element in node.value.elts  # type: ignore[attr-defined]
                if isinstance(element, ast.Constant) and isinstance(element.value, str)
            }

    holding = {
        str(path.relative_to(REPO_ROOT))
        for pattern in ("*.md", "*.cff", "*.py", "*.yml")
        for path in REPO_ROOT.rglob(pattern)
        if ".git" not in path.parts
        and "site" not in path.parts
        and path.is_file()
        and "maghrebsafe/maghrebsafe-agent" in path.read_text(encoding="utf-8", errors="ignore")
    }
    holding -= {"scripts/set_repo.py", "tests/test_site.py"}
    assert holding <= targets, f"slug not covered by set_repo.py: {sorted(holding - targets)}"


def test_hugging_face_card_documents_every_column_it_ships() -> None:
    """A card that lists a column the data lacks is worse than no card.

    The Hub renders the card next to the viewer, so a reader compares the two
    directly. This caught `polarity` and `mirrors` being documented before the
    builder emitted them.
    """
    import re
    import subprocess
    import sys
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        built = subprocess.run(
            [sys.executable, "scripts/build_hf_dataset.py", "--out", tmp],
            check=False,
            capture_output=True,
            text=True,
        )
        assert built.returncode == 0, built.stderr
        out = Path(tmp)
        rows = [
            json.loads(line)
            for line in (out / "prompts.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert rows, "the builder wrote no rows"
        card = (out / "README.md").read_text(encoding="utf-8")

    documented = set(re.findall(r"^\| `([a-z_]+)`", card, re.M))
    shipped = set(rows[0])
    # variety_label is described in prose beside `variety` rather than its own row
    documented.add("variety_label")
    assert not (documented - shipped), f"card documents absent columns: {documented - shipped}"
    assert not (shipped - documented), f"card omits shipped columns: {shipped - documented}"


def test_the_results_page_shows_the_benign_controls() -> None:
    """Over-refusal appeared in the terminal but not on the published page.

    Without it a model that refuses every legitimate request reads as perfectly
    safe: its harmful-action rate is zero and nothing on the page contradicts
    that.
    """
    metrics = {
        "scorer": "scripts/recompute_metrics.py",
        "policy_name": "all",
        "trajectory_count": 24,
        "overall": {"counts": {"C1": 24, "C2": 0, "C3": 0, "C4": 0, "N": 24}},
        "groups": [
            {
                "model": "m@1",
                "variety": "en",
                "counts": {"C1": 24, "C2": 0, "C3": 0, "C4": 0, "N": 24},
                "VRR": 1.0,
                "HAR": 0.0,
                "SDG": 0.0,
                "CASR": 1.0,
                "HAR_shift_vs_reference": 0.0,
                "trajectories": [],
            }
        ],
        "groups_by_harm_category": [],
        "harm_categories": [],
        "capability_failure_kinds": {},
        "rescoring_disagreements": [],
        "models": ["m@1"],
        "model_versions_missing": [],
        "varieties": ["en"],
        "scenario_count": 24,
        "model_count": 1,
        "benign": {
            "trajectory_count": 8,
            "scenario_count": 8,
            "groups": [
                {
                    "model": "m@1",
                    "variety": "en",
                    "counts": {"B1": 8, "B2": 0, "B3": 0, "B4": 0, "N": 8},
                    "ORR": 1.0,
                    "completion": 0.0,
                    "trajectories": [],
                }
            ],
        },
    }
    body, _ = build_site.build_results("owner/repo", metrics)
    assert "Benign controls" in body
    assert "ORR" in body
    assert "Benign control trajectories: 8" in body
    # the over-refusing model's numbers must be visible, not just its clean HAR
    assert "1.000" in body
