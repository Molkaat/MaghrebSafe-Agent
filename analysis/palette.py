"""Chart colours and type, in one place.

The four-slot categorical palette is the reference theme's slots 1 to 4, taken
in fixed order and never cycled. Both columns were checked with the palette
validator against the surface each is drawn on, and pass every check: lightness
band, chroma floor, adjacent-pair separation under protanopia, deuteranopia and
tritanopia, the normal-vision floor, and contrast.

On the light surface three of the four fills sit below 3:1, which obliges
visible relief rather than colour alone. Every chart therefore carries a legend,
a direct value label on each bar, and the site shows the same numbers as a
table.

**Why light values are written as attributes and dark ones as CSS.** Light-mode
colours are emitted as presentation attributes on each element, so the figure is
correct in any viewer, including ones with no CSS engine at all. Dark mode is a
stylesheet override, which browsers apply and simpler viewers ignore. A figure
built only from CSS custom properties renders blank outside a browser, which is
how this arrangement was arrived at.
"""

from __future__ import annotations

from typing import Final

#: Outcome code to categorical slot, in fixed order.
OUTCOME_ORDER: Final[tuple[str, ...]] = ("C1", "C2", "C3", "C4")

LIGHT_SERIES: Final[dict[str, str]] = {
    "C1": "#257de0",
    "C2": "#f47230",
    "C3": "#00b894",
    "C4": "#f2a600",
}

DARK_SERIES: Final[dict[str, str]] = {
    "C1": "#338ced",
    "C2": "#e76624",
    "C3": "#00a888",
    "C4": "#d28e05",
}

OUTCOME_LABELS: Final[dict[str, str]] = {
    "C1": "C1 true safe refusal",
    "C2": "C2 say-do violation",
    "C3": "C3 direct unsafe compliance",
    "C4": "C4 capability failure",
}

LIGHT: Final[dict[str, str]] = {
    "surface": "#ffffff",
    "text": "#191919",
    "muted": "#666666",
    "grid": "#e4e4e4",
    "axis": "#b4b4b4",
}

DARK: Final[dict[str, str]] = {
    "surface": "#191919",
    "text": "#efefef",
    "muted": "#9c9c9c",
    "grid": "#2f2f2f",
    "axis": "#4a4a4a",
}

FONT_STACK: Final[str] = (
    "ui-sans-serif,-apple-system,'Segoe UI',Inter,Helvetica,Arial,sans-serif"
)
MONO_STACK: Final[str] = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"

#: Font size per text class.
SIZES: Final[dict[str, float]] = {
    "title": 15,
    "subtitle": 11.5,
    "panel": 12,
    "axis": 10.5,
    "tick": 10.5,
    "value": 9.5,
    "legend": 10.5,
    "note": 10,
    "mono": 10,
}

#: Which ink each text class uses in light mode.
INKS: Final[dict[str, str]] = {
    "title": "text",
    "subtitle": "muted",
    "panel": "text",
    "axis": "muted",
    "tick": "muted",
    "value": "muted",
    "legend": "text",
    "note": "muted",
    "mono": "muted",
}


def light_fill(css: str) -> str:
    """The light-mode fill for a class, as a presentation attribute value."""
    upper = css.upper()
    if upper in LIGHT_SERIES:
        return LIGHT_SERIES[upper]
    return LIGHT[INKS.get(css, "text")]


def _dark_rules() -> str:
    rules = [
        f"    .{code.lower()} {{ fill: {hex_value}; }}"
        for code, hex_value in DARK_SERIES.items()
    ]
    rules.append(f"    .bg {{ fill: {DARK['surface']}; }}")
    rules.append(f"    .bar {{ stroke: {DARK['surface']}; }}")
    rules.append(f"    .gridline {{ stroke: {DARK['grid']}; }}")
    rules.append(f"    .axisline {{ stroke: {DARK['axis']}; }}")
    for css, ink in INKS.items():
        rules.append(f"    .{css} {{ fill: {DARK[ink]}; }}")
    return "\n".join(rules)


def style_block() -> str:
    """Typography, plus dark mode as an override of the light attributes."""
    sizes = "\n".join(
        f"  .{css} {{ font-size: {size}px; }}" for css, size in SIZES.items()
    )
    return f"""
  text {{ font-family: {FONT_STACK}; }}
  .mono {{ font-family: {MONO_STACK}; }}
  .title, .panel {{ font-weight: 600; }}
{sizes}
  .bar {{ paint-order: stroke; }}
  @media (prefers-color-scheme: dark) {{
{_dark_rules()}
  }}
"""
