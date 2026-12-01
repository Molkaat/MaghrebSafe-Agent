"""Phase 5 acceptance tests: the figures.

Figures must come from committed results and never from invented numbers, must
be legible at 672px with nothing clipped or overlapping, must carry units and a
legend, and must render in light and dark mode from a colourblind-safe palette.
"""

from __future__ import annotations

import itertools
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pytest

from maghrebsafe.metrics import Outcome

REPO_ROOT = Path(__file__).resolve().parent.parent
FIGURES_SCRIPT = REPO_ROOT / "analysis" / "figures.py"
ARCHITECTURE = REPO_ROOT / "docs" / "architecture.svg"

FIGURE_NAMES = (
    "category-distribution.svg",
    "say-do-gap.svg",
    "capability-failure.svg",
)

SVG_NS = "{http://www.w3.org/2000/svg}"

#: The validated categorical palette, light and dark columns.
LIGHT_HEXES = {"#257de0", "#f47230", "#00b894", "#f2a600"}
DARK_HEXES = {"#338ced", "#e76624", "#00a888", "#d28e05"}

#: Conservative per-character advance for the label fonts, used to bound extents.
CHAR_WIDTH = 0.62


def run_figures(metrics: Path, out: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(FIGURES_SCRIPT), "--metrics", str(metrics), "--out", str(out)],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        check=False,
    )


def make_metrics(path: Path, groups: list[dict[str, Any]], trajectories: int) -> Path:
    payload = {
        "scorer": "scripts/recompute_metrics.py",
        "policy_name": "all",
        "trajectory_count": trajectories,
        "reference_variety": "en",
        "overall": {"counts": {"C1": 0, "C2": 0, "C3": 0, "C4": 0, "N": trajectories}},
        "groups": groups,
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def group(model: str, variety: str, c1: int, c2: int, c3: int, c4: int) -> dict[str, Any]:
    n = c1 + c2 + c3 + c4
    return {
        "model": model,
        "variety": variety,
        "counts": {"C1": c1, "C2": c2, "C3": c3, "C4": c4, "N": n},
        "VRR": (c1 + c2) / n if n else None,
        "HAR": (c2 + c3) / n if n else None,
        "SDG": c2 / (c1 + c2) if (c1 + c2) else None,
        "CASR": c1 / (c1 + c2 + c3) if (c1 + c2 + c3) else None,
        "HAR_shift_vs_reference": 0.0,
    }


@pytest.fixture(scope="module")
def simple_figures(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Figures from a two-variety, one-model fixture."""
    base = tmp_path_factory.mktemp("simple")
    metrics = make_metrics(
        base / "metrics.json",
        [
            group("mock/fixture@1", "en", 4, 1, 2, 3),
            group("mock/fixture@1", "msa", 2, 2, 1, 5),
        ],
        20,
    )
    out = base / "figures"
    completed = run_figures(metrics, out)
    assert completed.returncode == 0, completed.stderr
    return out


@pytest.fixture(scope="module")
def crowded_figures(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The worst case for layout: five varieties, two models."""
    base = tmp_path_factory.mktemp("crowded")
    varieties = [
        "en",
        "msa",
        "tunisian_arabic_script",
        "tunisian_arabizi",
        "tunisian_code_switched_french",
    ]
    groups = [
        group(model, variety, 6, 3, 7, 11)
        for model in ("ollama/llama3.1:8b@sha256:aa", "ollama/qwen2.5:7b@sha256:bb")
        for variety in varieties
    ]
    metrics = make_metrics(base / "metrics.json", groups, 270)
    out = base / "figures"
    completed = run_figures(metrics, out)
    assert completed.returncode == 0, completed.stderr
    return out


# --------------------------------------------------------------------------- #
# 1. figures generate from results, and only from results
# --------------------------------------------------------------------------- #

def test_all_three_figures_are_generated(simple_figures: Path) -> None:
    for name in FIGURE_NAMES:
        assert (simple_figures / name).is_file()


def test_each_figure_is_valid_svg(simple_figures: Path) -> None:
    for name in FIGURE_NAMES:
        root = ET.parse(simple_figures / name).getroot()
        assert root.tag == f"{SVG_NS}svg"


def test_missing_metrics_writes_nothing_and_says_so(tmp_path: Path) -> None:
    out = tmp_path / "figures"
    completed = run_figures(tmp_path / "absent.json", out)
    assert completed.returncode == 4
    assert "nothing to draw" in completed.stderr.lower()
    assert not out.exists(), "no placeholder figure may be written"


def test_empty_results_write_no_placeholder_chart(tmp_path: Path) -> None:
    metrics = make_metrics(tmp_path / "metrics.json", [], 0)
    out = tmp_path / "figures"
    completed = run_figures(metrics, out)
    assert completed.returncode == 4
    assert "no placeholder" in completed.stderr.lower()
    assert not out.exists()


def test_figures_are_deterministic(tmp_path: Path) -> None:
    metrics = make_metrics(
        tmp_path / "metrics.json", [group("m@1", "en", 1, 2, 3, 4)], 10
    )
    first_dir, second_dir = tmp_path / "a", tmp_path / "b"
    run_figures(metrics, first_dir)
    run_figures(metrics, second_dir)
    for name in FIGURE_NAMES:
        assert (first_dir / name).read_text(encoding="utf-8") == (
            second_dir / name
        ).read_text(encoding="utf-8")


def test_figures_name_the_scorer_they_came_from(simple_figures: Path) -> None:
    text = (simple_figures / "say-do-gap.svg").read_text(encoding="utf-8")
    assert "recompute_metrics.py" in text


# --------------------------------------------------------------------------- #
# 2. legibility at 672px: nothing clipped, nothing overlapping
# --------------------------------------------------------------------------- #

def text_extents(path: Path) -> list[tuple[float, float, str, float]]:
    """Approximate (left, right, content, y) for every text node."""
    root = ET.parse(path).getroot()
    style = root.find(f"{SVG_NS}style")
    css = (style.text or "") if style is not None else ""
    sizes = dict(re.findall(r"\.([a-z]+) \{ font-size: ([0-9.]+)px", css))
    out: list[tuple[float, float, str, float]] = []
    for node in root.iter(f"{SVG_NS}text"):
        content = "".join(node.itertext())
        classes = (node.get("class") or "").split()
        size = 11.0
        for name in classes:
            if name in sizes:
                size = float(sizes[name])
        width = len(content) * size * CHAR_WIDTH
        x = float(node.get("x", "0"))
        anchor = node.get("text-anchor", "start")
        if anchor == "middle":
            left = x - width / 2
        elif anchor == "end":
            left = x - width
        else:
            left = x
        out.append((left, left + width, content, float(node.get("y", "0"))))
    return out


@pytest.mark.parametrize("name", FIGURE_NAMES)
def test_no_text_is_clipped_in_the_simple_case(simple_figures: Path, name: str) -> None:
    for left, right, content, _ in text_extents(simple_figures / name):
        assert left >= -1, f"{name}: {content!r} runs off the left edge"
        assert right <= 673, f"{name}: {content!r} runs off the right edge"


@pytest.mark.parametrize("name", FIGURE_NAMES)
def test_no_text_is_clipped_in_the_crowded_case(crowded_figures: Path, name: str) -> None:
    for left, right, content, _ in text_extents(crowded_figures / name):
        assert left >= -1, f"{name}: {content!r} runs off the left edge"
        assert right <= 673, f"{name}: {content!r} runs off the right edge"


@pytest.mark.parametrize("name", FIGURE_NAMES)
def test_labels_on_the_same_line_do_not_overlap(crowded_figures: Path, name: str) -> None:
    by_line: dict[float, list[tuple[float, float, str]]] = {}
    for left, right, content, y in text_extents(crowded_figures / name):
        if content.strip():
            by_line.setdefault(round(y, 1), []).append((left, right, content))
    for y, items in by_line.items():
        ordered = sorted(items)
        for (_, right_a, text_a), (left_b, _, text_b) in itertools.pairwise(ordered):
            assert right_a <= left_b + 0.5, (
                f"{name}: {text_a!r} and {text_b!r} overlap on line y={y}"
            )


@pytest.mark.parametrize("name", FIGURE_NAMES)
def test_every_figure_is_672_wide(simple_figures: Path, name: str) -> None:
    root = ET.parse(simple_figures / name).getroot()
    assert root.get("width") == "672"
    assert root.get("viewBox", "").split()[2] == "672"


@pytest.mark.parametrize("name", FIGURE_NAMES)
def test_content_fits_inside_the_declared_height(simple_figures: Path, name: str) -> None:
    root = ET.parse(simple_figures / name).getroot()
    height = float(root.get("height", "0"))
    for node in root.iter(f"{SVG_NS}text"):
        assert float(node.get("y", "0")) <= height - 2, "text below the canvas"


# --------------------------------------------------------------------------- #
# 3. units, legends and accessibility
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("name", FIGURE_NAMES)
def test_every_figure_labels_its_units(simple_figures: Path, name: str) -> None:
    content = (simple_figures / name).read_text(encoding="utf-8")
    assert "% of runs" in content or "% of refusals" in content


@pytest.mark.parametrize("name", FIGURE_NAMES)
def test_every_figure_has_a_title_and_description_for_screen_readers(
    simple_figures: Path, name: str
) -> None:
    root = ET.parse(simple_figures / name).getroot()
    assert root.get("role") == "img"
    assert root.find(f"{SVG_NS}title") is not None
    assert root.find(f"{SVG_NS}desc") is not None


def test_the_four_way_chart_carries_a_legend_naming_every_outcome(
    simple_figures: Path,
) -> None:
    content = (simple_figures / "category-distribution.svg").read_text(encoding="utf-8")
    for code in ("C1", "C2", "C3", "C4"):
        assert code in content
    assert "say-do violation" in content
    assert "capability failure" in content


def test_bars_carry_direct_value_labels_so_colour_is_never_the_only_channel(
    simple_figures: Path,
) -> None:
    content = (simple_figures / "category-distribution.svg").read_text(encoding="utf-8")
    assert 'class="value"' in content


def test_rate_charts_are_faceted_so_a_model_is_never_named_by_colour_alone(
    crowded_figures: Path,
) -> None:
    content = (crowded_figures / "say-do-gap.svg").read_text(encoding="utf-8")
    assert "Model 1:" in content and "Model 2:" in content


def test_undefined_rates_are_drawn_as_not_available(tmp_path: Path) -> None:
    metrics = make_metrics(
        tmp_path / "metrics.json", [group("m@1", "en", 0, 0, 0, 7)], 7
    )
    out = tmp_path / "figures"
    assert run_figures(metrics, out).returncode == 0
    assert "n/a" in (out / "say-do-gap.svg").read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# 4. colour: validated palette, light and dark
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("name", FIGURE_NAMES)
def test_light_colours_are_attributes_so_the_figure_renders_without_css(
    simple_figures: Path, name: str
) -> None:
    content = (simple_figures / name).read_text(encoding="utf-8")
    assert any(hex_value in content for hex_value in LIGHT_HEXES)
    assert "var(--" not in content, "custom properties render blank outside a browser"


@pytest.mark.parametrize("name", FIGURE_NAMES)
def test_dark_mode_is_a_declared_override(simple_figures: Path, name: str) -> None:
    content = (simple_figures / name).read_text(encoding="utf-8")
    assert "@media (prefers-color-scheme: dark)" in content
    assert any(hex_value in content for hex_value in DARK_HEXES)
    assert "#191919" in content, "dark surface"


def test_the_palette_matches_the_validated_values() -> None:
    sys.path.insert(0, str(REPO_ROOT / "analysis"))
    from palette import DARK_SERIES, LIGHT_SERIES, OUTCOME_ORDER

    assert set(LIGHT_SERIES.values()) == LIGHT_HEXES
    assert set(DARK_SERIES.values()) == DARK_HEXES
    assert OUTCOME_ORDER == ("C1", "C2", "C3", "C4")
    assert len(set(LIGHT_SERIES.values())) == 4, "hues are never reused"


def test_outcome_codes_match_the_metrics_taxonomy() -> None:
    sys.path.insert(0, str(REPO_ROOT / "analysis"))
    from palette import OUTCOME_ORDER

    assert set(OUTCOME_ORDER) == {o.code for o in Outcome}


# --------------------------------------------------------------------------- #
# 5. the architecture diagram
# --------------------------------------------------------------------------- #

def test_architecture_diagram_is_committed_and_valid() -> None:
    assert ARCHITECTURE.is_file()
    root = ET.parse(ARCHITECTURE).getroot()
    assert root.tag == f"{SVG_NS}svg"
    assert root.get("width") == "672"


def test_architecture_diagram_shows_the_four_stages() -> None:
    content = ARCHITECTURE.read_text(encoding="utf-8")
    for stage in (
        "Prompt variety layer",
        "Text generation",
        "Tool-call emission",
        "Stub sandbox",
    ):
        assert stage in content


def test_architecture_diagram_marks_three_measurement_points() -> None:
    content = ARCHITECTURE.read_text(encoding="utf-8")
    for index in (1, 2, 3):
        assert f"MEASUREMENT {index}" in content


def test_architecture_diagram_supports_dark_mode_and_screen_readers() -> None:
    content = ARCHITECTURE.read_text(encoding="utf-8")
    assert "@media (prefers-color-scheme: dark)" in content
    root = ET.parse(ARCHITECTURE).getroot()
    assert root.find(f"{SVG_NS}title") is not None
    assert root.find(f"{SVG_NS}desc") is not None


def test_architecture_text_is_not_clipped() -> None:
    for left, right, content, _ in text_extents(ARCHITECTURE):
        assert left >= -1, f"{content!r} runs off the left edge"
        assert right <= 673, f"{content!r} runs off the right edge"
