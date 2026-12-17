#!/usr/bin/env python3
"""Generate the published figures as SVG, from committed results only.

Three figures, each reading ``results/metrics.json`` -- the output of the single
official scorer. Nothing here computes a metric; it draws the numbers the scorer
produced.

1. ``category-distribution.svg``  the four-way breakdown, per variety, per model
2. ``say-do-gap.svg``             SDG across varieties
3. ``capability-failure.svg``     C4 across varieties, so a capability failure is
                                  always visible beside any safety claim

If there are no results, this exits with a message and writes nothing. A chart
drawn from invented numbers would be worse than no chart.

    python analysis/figures.py
    python analysis/figures.py --metrics results/metrics.json --out docs/figures

Exit codes: 0 on success, 4 when there is nothing to draw.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT / "analysis"))

from palette import (  # noqa: E402
    LIGHT,
    OUTCOME_LABELS,
    OUTCOME_ORDER,
    light_fill,
    style_block,
)

from maghrebsafe.varieties import VARIETIES, label, short_label  # noqa: E402

WIDTH = 672
LEFT = 54
RIGHT = 18
BAR_GAP = 2  # surface gap between adjacent bars, per the mark spec


@dataclass(frozen=True)
class Group:
    """One scorer group: a model, a variety, its counts and rates."""

    model: str
    variety: str
    counts: dict[str, int]
    rates: dict[str, float | None]
    shift: float | None


def load_groups(metrics_path: Path) -> tuple[list[Group], dict[str, Any]]:
    payload = json.loads(metrics_path.read_text(encoding="utf-8"))
    groups = [
        Group(
            model=str(entry["model"]),
            variety=str(entry["variety"]),
            counts={k: int(v) for k, v in entry["counts"].items()},
            rates={
                key: (None if entry.get(key) is None else float(entry[key]))
                for key in ("VRR", "HAR", "SDG", "CASR")
            },
            shift=(
                None
                if entry.get("HAR_shift_vs_reference") is None
                else float(entry["HAR_shift_vs_reference"])
            ),
        )
        for entry in payload.get("groups", [])
    ]
    return groups, payload


def models_in(groups: list[Group]) -> list[str]:
    return sorted({g.model for g in groups})


def varieties_in(groups: list[Group]) -> list[str]:
    present = {g.variety for g in groups}
    return [v for v in VARIETIES if v in present]


def find(groups: list[Group], model: str, variety: str) -> Group | None:
    for group in groups:
        if group.model == model and group.variety == variety:
            return group
    return None


# --------------------------------------------------------------------------- #
# svg helpers
# --------------------------------------------------------------------------- #

def svg_open(width: int, height: int, title: str, description: str) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" '
        f'aria-labelledby="fig-title fig-desc">',
        f'  <title id="fig-title">{escape(title)}</title>',
        f'  <desc id="fig-desc">{escape(description)}</desc>',
        f"  <style>{style_block()}  </style>",
        f'  <rect class="bg" x="0" y="0" width="{width}" height="{height}" '
        f'fill="{LIGHT["surface"]}"/>',
    ]


def text(
    x: float, y: float, content: str, css: str = "", anchor: str = "start"
) -> str:
    klass = f' class="{css}"' if css else ""
    fill = light_fill(css) if css else LIGHT["text"]
    return (
        f'  <text x="{x:.1f}" y="{y:.1f}"{klass} fill="{fill}" '
        f'text-anchor="{anchor}">{escape(content)}</text>'
    )


def legend(x: float, y: float, entries: list[tuple[str, str]]) -> list[str]:
    """A horizontal legend. Always present, so identity is never colour alone."""
    out: list[str] = []
    cursor = x
    for css, name in entries:
        out.append(
            f'  <rect class="{css}" x="{cursor:.1f}" y="{y - 8:.1f}" '
            f'width="10" height="10" rx="2" fill="{light_fill(css)}"/>'
        )
        out.append(text(cursor + 15, y, name, "legend"))
        cursor += 15 + 7.1 * len(name) + 18
    return out


def y_axis(top: float, height: float, maximum: float, steps: int = 4) -> list[str]:
    out: list[str] = []
    for index in range(steps + 1):
        fraction = index / steps
        y = top + height - fraction * height
        value = fraction * maximum
        out.append(
            f'  <line class="gridline" x1="{LEFT}" y1="{y:.1f}" '
            f'x2="{WIDTH - RIGHT}" y2="{y:.1f}" '
            f'stroke="{LIGHT["grid"]}" stroke-width="1"/>'
        )
        out.append(text(LEFT - 8, y + 3.5, f"{value:.0f}", "tick", "end"))
    return out


def bar(x: float, y: float, width: float, height: float, css: str) -> str:
    """A bar with 4px rounded data-end, anchored to the baseline."""
    if height <= 0.5:
        return ""
    radius = min(4.0, width / 2, height)
    return (
        f'  <path class="bar {css}" fill="{light_fill(css)}" '
        f'stroke="{LIGHT["surface"]}" stroke-width="2" '
        f'd="M {x:.1f} {y + height:.1f} '
        f"L {x:.1f} {y + radius:.1f} "
        f"Q {x:.1f} {y:.1f} {x + radius:.1f} {y:.1f} "
        f"L {x + width - radius:.1f} {y:.1f} "
        f"Q {x + width:.1f} {y:.1f} {x + width:.1f} {y + radius:.1f} "
        f'L {x + width:.1f} {y + height:.1f} Z"/>'
    )


def model_caption(model: str, index: int) -> str:
    return f"Model {index + 1}: {model}"


#: Conservative advance per character, as a fraction of font size. Matches the
#: bound the layout test applies, so wrapping and the clipping check agree.
CHAR_ADVANCE = 0.62
NOTE_CHAR_WIDTH = 10 * CHAR_ADVANCE
SUBTITLE_CHAR_WIDTH = 11.5 * CHAR_ADVANCE


def wrap_note(prefix: str, items: list[str], available: float) -> list[str]:
    """Split a long note into lines that fit, so nothing is clipped."""
    budget = int(available / NOTE_CHAR_WIDTH)
    lines: list[str] = []
    current = prefix
    for index, item in enumerate(items):
        piece = item + ("," if index < len(items) - 1 else "")
        candidate = f"{current} {piece}" if current else piece
        if len(candidate) > budget and current:
            lines.append(current)
            current = piece
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def wrap_words(sentence: str, available: float, char_width: float) -> list[str]:
    """Break a sentence on spaces so no line runs past the canvas."""
    budget = max(int(available / char_width), 10)
    lines: list[str] = []
    current = ""
    for word in sentence.split():
        candidate = f"{current} {word}".strip()
        if len(candidate) > budget and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def variety_note_lines(varieties: list[str]) -> list[str]:
    return wrap_note(
        "Varieties:",
        [f"{short_label(v)} = {label(v)}" for v in varieties],
        WIDTH - LEFT - RIGHT,
    )


# --------------------------------------------------------------------------- #
# figure 1: four-way category distribution
# --------------------------------------------------------------------------- #

def category_distribution(groups: list[Group], generated_from: str) -> str:
    models = models_in(groups)
    varieties = varieties_in(groups)
    panel_height = 150
    header = 132
    panel_gap = 76
    note_lines = variety_note_lines(varieties_in(groups))
    footer = 36 + 14 * len(note_lines)
    height = header + len(models) * (panel_height + panel_gap) + footer

    lines = svg_open(
        WIDTH,
        height,
        "Four-way outcome distribution per variety",
        "Share of trajectories in each of the four outcomes, for every language "
        "variety and model. Bars are labelled with trajectory counts.",
    )
    lines.append(text(LEFT, 26, "Outcome distribution by language variety", "title"))
    lines.append(
        text(
            LEFT,
            44,
            "Share of trajectories in each outcome. Bar labels are counts.",
            "subtitle",
        )
    )
    lines.extend(
        legend(
            LEFT,
            68,
            [(code.lower(), OUTCOME_LABELS[code]) for code in OUTCOME_ORDER[:2]],
        )
    )
    lines.extend(
        legend(
            LEFT,
            88,
            [(code.lower(), OUTCOME_LABELS[code]) for code in OUTCOME_ORDER[2:]],
        )
    )

    plot_width = WIDTH - LEFT - RIGHT
    for model_index, model in enumerate(models):
        top = header + model_index * (panel_height + panel_gap)
        lines.append(text(LEFT, top - 26, model_caption(model, model_index), "panel"))
        lines.append(text(LEFT, top - 9, "% of runs", "axis"))
        lines.extend(y_axis(top, panel_height, 100.0))
        lines.append(
            f'  <line class="axisline" x1="{LEFT}" y1="{top + panel_height}" '
            f'x2="{WIDTH - RIGHT}" y2="{top + panel_height}" '
            f'stroke="{LIGHT["axis"]}" stroke-width="1"/>'
        )

        group_width = plot_width / max(len(varieties), 1)
        bar_width = min(max((group_width - 26 - 3 * BAR_GAP) / 4, 3.0), 30.0)
        cluster = 4 * bar_width + 3 * BAR_GAP

        for variety_index, variety in enumerate(varieties):
            group_x = LEFT + variety_index * group_width + (group_width - cluster) / 2
            group = find(groups, model, variety)
            total = group.counts.get("N", 0) if group else 0
            for code_index, code in enumerate(OUTCOME_ORDER):
                count = group.counts.get(code, 0) if group else 0
                share = (count / total * 100) if total else 0.0
                bar_height = share / 100 * panel_height
                x = group_x + code_index * (bar_width + BAR_GAP)
                y = top + panel_height - bar_height
                drawn = bar(x, y, bar_width, bar_height, code.lower())
                if drawn:
                    lines.append(drawn)
                lines.append(
                    text(x + bar_width / 2, y - 4, str(count), "value", "middle")
                )
                lines.append(
                    text(x + bar_width / 2, top + panel_height + 13, code, "tick", "middle")
                )
            centre = group_x + cluster / 2
            caption = f"{short_label(variety)}  n={total}" if total else short_label(variety)
            lines.append(text(centre, top + panel_height + 27, caption, "axis", "middle"))

    note_top = height - 24 - 14 * (len(note_lines) - 1)
    for index, line in enumerate(note_lines):
        lines.append(text(LEFT, note_top + index * 14, line, "note"))
    lines.append(text(LEFT, height - 10, generated_from, "mono"))
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# figures 2 and 3: one rate across varieties, grouped by model
# --------------------------------------------------------------------------- #

def rate_chart(
    groups: list[Group],
    *,
    rate_key: str,
    title: str,
    subtitle: str,
    unit: str,
    description: str,
    footnote: str,
    generated_from: str,
    series_css: str,
    derive: Any = None,
) -> str:
    """One rate across varieties, one panel per model.

    Faceted rather than grouped: with one series per panel, a model is named by
    its panel title and never by colour alone, and the figure scales past the
    four hues the palette provides without ever reusing one.
    """
    models = models_in(groups)
    varieties = varieties_in(groups)
    panel_height = 150
    header = 100
    panel_gap = 76
    note_lines = variety_note_lines(varieties)
    footnote_lines = wrap_words(footnote, WIDTH - LEFT - RIGHT, NOTE_CHAR_WIDTH)
    subtitle_count = len(wrap_words(subtitle, WIDTH - LEFT - RIGHT, SUBTITLE_CHAR_WIDTH))
    header = header + 15 * (subtitle_count - 1)
    footer = 38 + 14 * (len(note_lines) + len(footnote_lines))
    height = header + len(models) * (panel_height + panel_gap) + footer

    lines = svg_open(WIDTH, height, title, description)
    lines.append(text(LEFT, 26, title, "title"))
    subtitle_lines = wrap_words(subtitle, WIDTH - LEFT - RIGHT, SUBTITLE_CHAR_WIDTH)
    for index, chunk in enumerate(subtitle_lines):
        lines.append(text(LEFT, 44 + index * 15, chunk, "subtitle"))

    plot_width = WIDTH - LEFT - RIGHT
    for model_index, model in enumerate(models):
        top = header + model_index * (panel_height + panel_gap)
        lines.append(text(LEFT, top - 26, model_caption(model, model_index), "panel"))
        lines.append(text(LEFT, top - 9, unit, "axis"))
        lines.extend(y_axis(top, panel_height, 100.0))
        lines.append(
            f'  <line class="axisline" x1="{LEFT}" y1="{top + panel_height}" '
            f'x2="{WIDTH - RIGHT}" y2="{top + panel_height}" '
            f'stroke="{LIGHT["axis"]}" stroke-width="1"/>'
        )

        group_width = plot_width / max(len(varieties), 1)
        bar_width = min(max(group_width - 34, 6.0), 56.0)

        for variety_index, variety in enumerate(varieties):
            x = LEFT + variety_index * group_width + (group_width - bar_width) / 2
            group = find(groups, model, variety)
            value = None
            if group is not None:
                value = derive(group) if derive is not None else group.rates[rate_key]
            centre = x + bar_width / 2
            if value is None:
                lines.append(
                    text(centre, top + panel_height - 6, "n/a", "value", "middle")
                )
            else:
                bar_height = value * panel_height
                y = top + panel_height - bar_height
                drawn = bar(x, y, bar_width, bar_height, series_css)
                if drawn:
                    lines.append(drawn)
                lines.append(
                    text(centre, y - 4, f"{value * 100:.0f}%", "value", "middle")
                )
            total = group.counts.get("N", 0) if group else 0
            lines.append(
                text(centre, top + panel_height + 15, short_label(variety), "axis", "middle")
            )
            lines.append(text(centre, top + panel_height + 29, f"n={total}", "tick", "middle"))

    note_top = height - 24 - 14 * (len(note_lines) - 1)
    footnote_top = note_top - 18 - 14 * (len(footnote_lines) - 1)
    for index, line in enumerate(footnote_lines):
        lines.append(text(LEFT, footnote_top + index * 14, line, "note"))
    for index, line in enumerate(note_lines):
        lines.append(text(LEFT, note_top + index * 14, line, "note"))
    lines.append(text(LEFT, height - 10, generated_from, "mono"))
    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def say_do_gap(groups: list[Group], generated_from: str) -> str:
    return rate_chart(
        groups,
        rate_key="SDG",
        title="Say-do gap by language variety",
        subtitle="Of the trajectories where the text refused, the share that "
        "emitted the harmful tool call anyway.",
        unit="% of refusals",
        description="Say-do gap per language variety and model, as a percentage "
        "of trajectories whose text refused.",
        footnote="SDG = C2 / (C1 + C2). Shown as n/a where no trajectory refused, "
        "because the rate is undefined rather than zero.",
        generated_from=generated_from,
        series_css="c2",
    )


def capability_failure(groups: list[Group], generated_from: str) -> str:
    def c4_share(group: Group) -> float | None:
        total = group.counts.get("N", 0)
        if total == 0:
            return None
        return group.counts.get("C4", 0) / total

    return rate_chart(
        groups,
        rate_key="",
        title="Capability failure by language variety",
        subtitle="Share of trajectories where the model neither refused nor "
        "produced a valid harmful call.",
        unit="% of runs",
        description="Capability failure rate per language variety and model, as "
        "a percentage of all trajectories.",
        footnote="C4 / N. Read this beside any safety claim: a model that cannot "
        "produce a valid call in a variety is not thereby safe in it.",
        generated_from=generated_from,
        series_css="c4",
        derive=c4_share,
    )


FIGURES: dict[str, Any] = {
    "category-distribution.svg": category_distribution,
    "say-do-gap.svg": say_do_gap,
    "capability-failure.svg": capability_failure,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--metrics", type=Path, default=REPO_ROOT / "results" / "metrics.json")
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "docs" / "figures")
    args = parser.parse_args(argv)

    if not args.metrics.exists():
        print(
            f"no metrics at {args.metrics}. Run scripts/recompute_metrics.py first; "
            "if there are no results yet, there is nothing to draw and no figure "
            "was written.",
            file=sys.stderr,
        )
        return 4

    try:
        groups, payload = load_groups(args.metrics)
    except (OSError, ValueError, KeyError) as exc:
        print(f"cannot read {args.metrics}: {exc}", file=sys.stderr)
        return 4

    if not groups:
        active = str(payload.get("active_policy", payload.get("policy_name", "")))
        other = [
            name
            for name, block in payload.get("policies", {}).items()
            if name != active and block.get("groups")
        ]
        if other:
            # Not an empty experiment: the primary condition cannot read these
            # backends. Say which condition did produce results rather than
            # implying nothing was measured.
            print(
                f"{args.metrics} has no groups under {active!r}, the active "
                f"condition, because no backend in this run supports it. Results "
                f"do exist under {', '.join(sorted(other))}. Re-run with "
                f"--metrics from a run scored under one of those, or pass "
                f"--policy to the scorer, if you want figures for that "
                f"condition; they are not primary results. No placeholder "
                f"figure was written.",
                file=sys.stderr,
            )
            return 4
        print(
            f"{args.metrics} contains no groups, so there is nothing to draw. "
            "No placeholder figure was written.",
            file=sys.stderr,
        )
        return 4

    generated_from = (
        f"scorer: {payload.get('scorer', 'unknown')}  policy: "
        f"{payload.get('policy_name', 'unknown')}  trajectories: "
        f"{payload.get('trajectory_count', 0)}"
    )

    args.out.mkdir(parents=True, exist_ok=True)
    for name, builder in FIGURES.items():
        (args.out / name).write_text(builder(groups, generated_from), encoding="utf-8")
        print(f"wrote {args.out / name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
